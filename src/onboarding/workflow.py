"""Onboarding workflow engine — the orchestrating glue.

Ties together agent (decisions), governance (guardrails), connectors (execution),
state (resumability), and audit (traceability). Properties:

- **Idempotent**: correlation_id derived from the Workday event id; re-running a
  completed event is a no-op, an interrupted one resumes from the last step.
- **Reliable**: per-step retry with exponential backoff + jitter; the agent decides
  remediation on failure; unrecoverable steps escalate to a FreshService ticket (HITL).
- **Governed**: every step is authorized before execution; gated steps need approval.
- **Explainable**: emits both a technical trace and a plain-language summary.
"""
from __future__ import annotations

import random
import time

from .agent import OnboardingAgent
from .audit import AuditLogger
from .config import Config
from .connectors import ConnectorRegistry
from .connectors.base import ConnectorError
from .governance import Governance
from .models import (
    Actor,
    StepStatus,
    WorkdayEvent,
    WorkflowState,
    WorkflowStatus,
)
from .state import StateStore


class OnboardingWorkflow:
    def __init__(self, *, config: Config, agent: OnboardingAgent, governance: Governance,
                 registry: ConnectorRegistry, state: StateStore, audit: AuditLogger):
        self.cfg = config
        self.agent = agent
        self.gov = governance
        self.reg = registry
        self.state = state
        self.audit = audit

    # ------------------------------------------------------------------ run --
    def run(self, event: WorkdayEvent) -> WorkflowState:
        cid = f"wf-{event.event_id}"  # deterministic => idempotent

        if self.cfg.workflow.idempotency and self.state.exists(cid):
            st = self.state.load(cid)
            if st and st.is_terminal:
                self._trace(st, "Idempotent replay: workflow already terminal; no-op.")
                return st
            if st:  # resume an interrupted run
                self._trace(st, f"Resuming from step index {st.current_step_index}.")
                return self._provision(st)

        st = WorkflowState(correlation_id=cid, event=event)
        self.audit.record(correlation_id=cid, actor=Actor.system, action="workflow_started",
                          target=event.worker.employee_id,
                          metadata={"event_id": event.event_id})

        # ---- planning (agent) ----
        st.status = WorkflowStatus.planning
        self._trace(st, f"Planning onboarding for {event.worker.full_name} "
                        f"({event.worker.job_title}, {event.worker.department}).")
        plan = self.agent.build_plan(event.worker)
        try:
            plan = self.gov.screen_plan(plan)
        except PermissionError as exc:
            st.status = WorkflowStatus.failed
            self._trace(st, f"Plan blocked by governance: {exc}")
            self.audit.record(correlation_id=cid, actor=Actor.system, action="plan_blocked",
                              target=event.worker.employee_id, outcome="blocked",
                              rationale=str(exc))
            self.state.save(st)
            return st

        st.plan = plan
        self.audit.record(correlation_id=cid, actor=Actor.agent, action="plan_created",
                          target=event.worker.employee_id,
                          rationale=plan.summary_rationale,
                          metadata={"confidence": plan.confidence,
                                    "needs_human_review": plan.needs_human_review,
                                    "source": "agent"})
        self._trace(st, f"Agent plan: {len(plan.steps)} steps, confidence "
                        f"{plan.confidence:.2f}." +
                        (f" REVIEW: {plan.review_reason}" if plan.needs_human_review else ""))
        self.state.save(st)
        return self._provision(st)

    # ----------------------------------------------------------- provisioning --
    def _provision(self, st: WorkflowState) -> WorkflowState:
        st.status = WorkflowStatus.provisioning
        plan = st.plan
        assert plan is not None

        # Process any step that isn't already finished. This handles three cases with
        # one loop: first run (all pending), crash-resume (skip succeeded, redo
        # pending/in_progress — connectors are idempotent), and approve-then-resume
        # (a previously gated step is now pending again).
        done = {StepStatus.succeeded, StepStatus.skipped, StepStatus.escalated}
        for idx, step in enumerate(plan.steps):
            if step.status in done:
                continue
            st.current_step_index = idx

            decision = self.gov.authorize_step(step)
            if not decision.allowed:
                if decision.needs_approval:
                    self._escalate_for_approval(st, step)
                else:
                    step.status = StepStatus.skipped
                    step.error = decision.reason
                    self._trace(st, f"[{step.step_id}] skipped: {decision.reason}")
                    self.audit.record(correlation_id=st.correlation_id, actor=Actor.system,
                                      action="step_skipped", target=step.step_id,
                                      outcome="blocked", rationale=decision.reason)
                self.state.save(st)
                continue

            self._execute_step(st, step)
            self.state.save(st)  # persist after each step => resumable

        st.status = (WorkflowStatus.completed
                     if all(s.status == StepStatus.succeeded for s in plan.steps)
                     else WorkflowStatus.completed_with_exceptions)
        self._finalize_explainability(st)
        self.audit.record(correlation_id=st.correlation_id, actor=Actor.system,
                          action="workflow_finished", target=st.event.worker.employee_id,
                          outcome=st.status.value)
        self.state.save(st)
        return st

    def _execute_step(self, st: WorkflowState, step) -> None:
        connector = self.reg.get(step.connector)
        r = self.cfg.workflow.retries
        step.status = StepStatus.in_progress

        while True:
            step.attempts += 1
            try:
                result = connector.execute(step.action, step.params)
                step.status = StepStatus.succeeded
                step.result = result.to_dict()
                self._trace(st, f"[{step.step_id}] {result.message or 'ok'}")
                self.audit.record(correlation_id=st.correlation_id, actor=Actor.system,
                                  action=f"{step.connector}.{step.action}",
                                  target=step.params.get("email", step.step_id),
                                  outcome="success", after=result.to_dict(),
                                  rationale=step.rationale)
                return
            except ConnectorError as exc:
                # agent decides remediation
                decision = self.agent.handle_exception(
                    st.event.worker, step, str(exc), exc.retryable,
                    step.attempts, r.max_attempts)
                self._trace(st, f"[{step.step_id}] error: {exc} -> agent: {decision['action']}")
                self.audit.record(correlation_id=st.correlation_id, actor=Actor.agent,
                                  action="exception_decision", target=step.step_id,
                                  outcome=decision["action"], rationale=decision["rationale"])
                if decision["action"] == "retry" and step.attempts < r.max_attempts:
                    self._backoff(r, step.attempts)
                    continue
                if decision["action"] == "skip":
                    step.status = StepStatus.skipped
                    step.error = str(exc)
                    return
                # escalate
                step.status = StepStatus.escalated
                step.error = str(exc)
                self._open_ticket(st, step, reason=str(exc))
                return

    # ----------------------------------------------------------- escalation --
    def _escalate_for_approval(self, st: WorkflowState, step) -> None:
        step.status = StepStatus.awaiting_approval
        self._trace(st, f"[{step.step_id}] awaiting human approval "
                        f"(sensitivity={step.sensitivity.value}).")
        self.audit.record(correlation_id=st.correlation_id, actor=Actor.system,
                          action="approval_required", target=step.step_id,
                          outcome="awaiting_approval", rationale=step.rationale)
        self._open_ticket(st, step, reason="Requires human approval before provisioning",
                          subject_prefix="APPROVAL")

    def _open_ticket(self, st: WorkflowState, step, reason: str,
                     subject_prefix: str = "ONBOARDING") -> None:
        if not self.reg.has("freshservice"):
            return
        worker = st.event.worker
        subject = f"[{subject_prefix}] {worker.full_name} — {step.connector}.{step.action}"
        res = self.reg.get("freshservice").execute("create_ticket", {
            "subject": subject,
            "description": f"{reason}\n\n{st.plan.content.it_ticket_body if st.plan else ''}",
            "requester_email": worker.manager_email, "priority": "high", "group": "IT",
        })
        self._trace(st, f"[{step.step_id}] FreshService ticket {res.external_id} opened.")
        self.audit.record(correlation_id=st.correlation_id, actor=Actor.system,
                          action="ticket_opened", target=res.external_id,
                          outcome="success", rationale=reason)

    # -------------------------------------------------- human approval API ----
    def approve_step(self, correlation_id: str, step_id: str, approver: str) -> WorkflowState:
        st = self.state.load(correlation_id)
        if not st or not st.plan:
            raise KeyError(f"No workflow {correlation_id}")
        for step in st.plan.steps:
            if step.step_id == step_id:
                step.approved_by = approver
                step.requires_approval = False
                step.status = StepStatus.pending
                self.audit.record(correlation_id=correlation_id, actor=Actor.human,
                                  action="step_approved", target=step_id,
                                  outcome="approved", rationale=f"approved by {approver}")
                self._trace(st, f"[{step_id}] approved by {approver}; will provision on resume.")
                self.state.save(st)
                break
        return self._provision(st)

    # --------------------------------------------------------------- helpers --
    def _backoff(self, r, attempt: int) -> None:
        delay = min(r.backoff_base_seconds * (2 ** (attempt - 1)), r.backoff_max_seconds)
        if r.jitter:
            delay *= 0.5 + random.random()
        time.sleep(min(delay, 2))  # capped in prototype

    def _trace(self, st: WorkflowState, line: str) -> None:
        st.explainability.technical_trace.append(line)

    def _finalize_explainability(self, st: WorkflowState) -> None:
        if not self.cfg.workflow.dual_explainability or not st.plan:
            return
        plan = st.plan
        ok = sum(1 for s in plan.steps if s.status == StepStatus.succeeded)
        gated = [s.step_id for s in plan.steps if s.status == StepStatus.awaiting_approval]
        escalated = [s.step_id for s in plan.steps if s.status == StepStatus.escalated]
        worker = st.event.worker
        lines = [
            f"{worker.full_name} ({worker.job_title}, {worker.department}) was onboarded "
            f"automatically. {ok} of {len(plan.steps)} access items were provisioned.",
        ]
        if gated:
            lines.append(f"{len(gated)} item(s) need a quick human approval because they grant "
                         f"sensitive access; an IT ticket was opened for sign-off.")
        if escalated:
            lines.append(f"{len(escalated)} item(s) couldn't be completed automatically and were "
                         f"sent to IT as a ticket so nothing is missed.")
        if not gated and not escalated:
            lines.append("Everything was set up with no manual steps required. "
                         "The new hire will have access before day one.")
        st.explainability.plain_language_summary = " ".join(lines)
