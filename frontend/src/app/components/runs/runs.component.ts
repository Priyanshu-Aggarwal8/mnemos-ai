import { Component, OnInit } from '@angular/core';
import { CommonModule } from '@angular/common';
import { ActivatedRoute, RouterLink } from '@angular/router';
import { ApiService, AgentRunSummary, RunSpanItem } from '../../services/api.service';

@Component({
  selector: 'app-runs',
  standalone: true,
  imports: [CommonModule, RouterLink],
  templateUrl: './runs.component.html',
  styleUrl: './runs.component.scss'
})
export class RunsComponent implements OnInit {
  runs: AgentRunSummary[] = [];
  summary = { total: 0, completed: 0, halted: 0, failed: 0, avg_latency_ms: 0 };
  statusFilter = '';
  loading = false;

  selectedRun: AgentRunSummary | null = null;
  spans: RunSpanItem[] = [];
  integrity: any = null;
  verifying = false;
  expandedSpanId: string | null = null;

  constructor(private api: ApiService, private route: ActivatedRoute) {}

  ngOnInit(): void {
    const queryRunId = this.route.snapshot.queryParamMap.get('runId');
    this.loadRuns(queryRunId || undefined);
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
}
