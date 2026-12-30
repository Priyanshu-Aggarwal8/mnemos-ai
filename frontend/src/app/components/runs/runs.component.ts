import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService, AgentDefinition, AgentRunSummary, RunSpanItem } from '../../services/api.service';
import { ToastService } from '../../services/toast.service';
import { environment } from '../../../environments/environment';

@Component({
  selector: 'app-runs',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './runs.component.html',
  styleUrl: './runs.component.scss'
})
export class RunsComponent implements OnInit {
  activeTab: 'traces' | 'triggers' = 'traces';
  runs: AgentRunSummary[] = [];
  summary = { total: 0, completed: 0, halted: 0, failed: 0, avg_latency_ms: 0 };
  statusFilter = '';
  loading = false;

  selectedRun: AgentRunSummary | null = null;
  spans: RunSpanItem[] = [];
  integrity: any = null;
  verifying = false;
  expandedSpanId: string | null = null;

  // Triggers tab state
  readonly webhookBaseUrl = environment.apiUrl;
  triggers: any[] = [];
  agents: AgentDefinition[] = [];
  newTriggerName = '';
  newTriggerAgentId = '';
  newTriggerType: 'webhook' | 'cron' = 'webhook';
  newTriggerCron = '0 9 * * *';
  newTriggerPrompt = 'Run scheduled agent check.';
  savingTrigger = false;

  constructor(
    private api: ApiService,
    private route: ActivatedRoute,
    private toast: ToastService
  ) {}

  ngOnInit(): void {
    const queryRunId = this.route.snapshot.queryParamMap.get('runId');
    this.loadRuns(queryRunId || undefined);
    this.loadTriggers();
    this.api.getAgents().subscribe({
      next: (list) => {
        this.agents = list || [];
        if (!this.newTriggerAgentId && this.agents.length > 0) this.newTriggerAgentId = this.agents[0].id;
      }
    });
  }

  get maxSpanLatency(): number {
    return Math.max(1, ...this.spans.map((s) => Number(s.latency_ms || 0)));
  }

  loadRuns(autoSelectId?: string): void {
    this.loading = true;
    this.api.getRuns(this.statusFilter).subscribe({
      next: (res) => {
        this.loading = false;
        this.summary = res.summary || this.summary;
        this.runs = res.runs || [];
        const target = autoSelectId
          ? this.runs.find((r) => r.id === autoSelectId)
          : this.selectedRun
            ? this.runs.find((r) => r.id === this.selectedRun!.id)
            : this.runs[0];
        if (target) this.selectRun(target.id);
      },
      error: () => {
        this.loading = false;
      }
    });
  }

  setFilter(status: string): void {
    this.statusFilter = status;
    this.loadRuns();
  }

  selectRun(runId: string): void {
    this.api.getRunDetail(runId).subscribe({
      next: (res) => {
        this.selectedRun = res.run;
        this.spans = res.spans || [];
        this.integrity = res.integrity;
        this.expandedSpanId = this.spans[0]?.id || null;
      }
    });
  }

  verifySelected(): void {
    if (!this.selectedRun) return;
    this.verifying = true;
    this.api.verifyRunChain(this.selectedRun.id).subscribe({
      next: (res) => {
        this.verifying = false;
        this.integrity = res;
      },
      error: () => {
        this.verifying = false;
      }
    });
  }

  toggleSpan(id: string): void {
    this.expandedSpanId = this.expandedSpanId === id ? null : id;
  }

  latencyWidth(ms: number): number {
    return Math.max(6, Math.min(100, (Number(ms || 0) / this.maxSpanLatency) * 100));
  }

  shortHash(h?: string | null): string {
    if (!h) return '—';
    return h === 'GENESIS' ? 'GENESIS' : `${h.slice(0, 10)}…`;
  }

  loadTriggers(): void {
    this.api.getTriggers().subscribe({
      next: (list) => (this.triggers = list || []),
      error: () => (this.triggers = [])
    });
  }

  createTrigger(): void {
    if (!this.newTriggerName.trim() || !this.newTriggerAgentId) return;
    this.savingTrigger = true;
    this.api
      .createTrigger({
        agent_id: this.newTriggerAgentId,
        name: this.newTriggerName.trim(),
        trigger_type: this.newTriggerType,
        cron_expr: this.newTriggerType === 'cron' ? this.newTriggerCron.trim() : undefined,
        default_prompt: this.newTriggerPrompt.trim() || 'Run scheduled agent check.'
      })
      .subscribe({
        next: () => {
          this.savingTrigger = false;
          this.newTriggerName = '';
          this.toast.push('Trigger created', 'success');
          this.loadTriggers();
        },
        error: (err) => {
          this.savingTrigger = false;
          this.toast.push(err.error?.detail || 'Could not create trigger', 'error');
        }
      });
  }

  toggleTriggerEnabled(t: any): void {
    this.api.toggleTrigger(t.id, !t.enabled).subscribe({
      next: (updated) => {
        t.enabled = updated.enabled;
        this.toast.push(updated.enabled ? 'Trigger enabled' : 'Trigger paused', 'info');
      }
    });
  }

  deleteTrigger(id: string): void {
    this.api.deleteTrigger(id).subscribe({
      next: () => {
        this.triggers = this.triggers.filter((t) => t.id !== id);
        this.toast.push('Trigger deleted', 'success');
      }
    });
  }

  copyText(val: string, msg: string): void {
    navigator.clipboard?.writeText(val).then(() => this.toast.push(msg, 'success'));
  }
}
