import { Component, OnInit, OnDestroy, inject } from '@angular/core';
import { CommonModule } from '@angular/common';
import { FormsModule } from '@angular/forms';
import { ActivatedRoute, Router, RouterLink } from '@angular/router';
import { ApiService, Organization } from '../../services/api.service';
import { ToastService } from '../../services/toast.service';
import { AuthService } from '../../services/auth.service';
import { ThemeMode, ThemeService } from '../../services/theme.service';
import { Subscription } from 'rxjs';
import { BRAND_NAME } from '../../core/brand';

interface ThemeOption {
  id: ThemeMode;
  label: string;
  description: string;
}

@Component({
  selector: 'app-settings',
  standalone: true,
  imports: [CommonModule, FormsModule, RouterLink],
  templateUrl: './settings.component.html',
  styleUrl: './settings.component.scss'
})
export class SettingsComponent implements OnInit, OnDestroy {
  readonly brandName = BRAND_NAME;
  readonly themeOptions: ThemeOption[] = [
    { id: 'light', label: 'Light', description: 'Crisp white & ash neutral theme' },
    { id: 'dark', label: 'Dark', description: 'Layered slate dark theme' },
    { id: 'system', label: 'System', description: 'Match your device appearance' }
  ];

  isOnboarding = false;
  organizations: Organization[] = [];
  userEmail = '';

  newOrgName = '';
  isCreatingOrg = false;

  joinOrgId = '';
  joinInviteCode = '';
  isJoiningOrg = false;
  joinErrorMessage = '';
  isRotatingInvite = false;

  selectedOrgId = '';
  embedrouteStatus: any = null;
  ollamaStatus: any = null;
  providers: any[] = [];
  loadingRuntime = false;

  // Quantized Ollama pull & EmbedRoute hot-load
  ollamaPullModelName = 'qwen2.5:1.5b';
  isPullingOllama = false;
  localEmbedRouteModels: any[] = [];
  selectedEmbedRouteModel = '';
  embedRoutePrecision = 'q4_k';
  isLoadingModel = false;

  themeMode: ThemeMode = 'dark';

  private orgIdSub: Subscription | null = null;
  private userSub: Subscription | null = null;
  private themeSub: Subscription | null = null;
  private route = inject(ActivatedRoute);
  private router = inject(Router);
  private theme = inject(ThemeService);

  constructor(
    private api: ApiService,
    private auth: AuthService,
    private toast: ToastService
  ) {}

  ngOnInit(): void {
    this.isOnboarding = this.route.snapshot.data['isOnboarding'] || false;
    this.themeMode = this.theme.mode;
    this.loadOrganizations();

    this.themeSub = this.theme.mode$.subscribe(mode => {
      this.themeMode = mode;
    });

    this.userSub = this.auth.user$.subscribe(user => {
      this.userEmail = user?.email ?? '';
    });

    this.orgIdSub = this.auth.orgId$.subscribe(orgId => {
      if (orgId && !this.selectedOrgId) {
        this.selectedOrgId = orgId;
        this.onOrgChange();
      }
    });
  }

  ngOnDestroy(): void {
    this.orgIdSub?.unsubscribe();
    this.userSub?.unsubscribe();
    this.themeSub?.unsubscribe();
  }

  get hasOrganization(): boolean {
    return !!this.selectedOrgId && this.selectedOrgId.length > 0;
  }

  get selectedOrganizationName(): string {
    return this.organizations.find(o => o.id === this.selectedOrgId)?.name ?? 'Organization';
  }

  get selectedOrganizationInviteCode(): string {
    return this.organizations.find(o => o.id === this.selectedOrgId)?.invite_code ?? '';
  }

  copyInviteCode(): void {
    const code = this.selectedOrganizationInviteCode;
    if (!code) return;
    navigator.clipboard.writeText(code).then(() => {
      this.toast.push('Invite code copied', 'success');
    }).catch(() => {
      this.toast.push('Could not copy invite code', 'error');
    });
  }

  rotateInviteCode(): void {
    if (!this.selectedOrgId || this.isRotatingInvite) return;
    this.isRotatingInvite = true;
    this.api.rotateInviteCode(this.selectedOrgId).subscribe({
      next: (res) => {
        this.isRotatingInvite = false;
        const org = this.organizations.find(o => o.id === this.selectedOrgId);
        if (org) org.invite_code = res.invite_code;
        this.toast.push('Invite code rotated', 'success');
      },
      error: () => {
        this.isRotatingInvite = false;
        this.toast.push('Could not rotate invite code', 'error');
      }
    });
  }

  setTheme(mode: ThemeMode): void {
    this.theme.setMode(mode);
    this.toast.push(`Theme set to ${mode}`, 'info');
  }

  copyOrgId(): void {
    if (!this.selectedOrgId) return;
    navigator.clipboard.writeText(this.selectedOrgId).then(() => {
      this.toast.push('Organization ID copied', 'success');
    }).catch(() => {
      this.toast.push('Could not copy organization ID', 'error');
    });
  }

  logout(): void {
    this.auth.logout().subscribe({
      next: () => this.router.navigate(['/login']),
      error: () => this.toast.push('Logout failed', 'error')
    });
  }

  loadOrganizations(): void {
    this.api.getOrganizations().subscribe({
      next: (data) => {
        this.organizations = data;
        const currentOrgId = this.auth.getOrgId();
        if (currentOrgId && data.find(o => o.id === currentOrgId)) {
          this.selectedOrgId = currentOrgId;
        } else if (data.length > 0 && !this.selectedOrgId) {
          this.selectedOrgId = data[0].id;
        }
        if (this.selectedOrgId) {
          this.onOrgChange();
        } else if (!this.isOnboarding) {
          this.router.navigate(['/onboarding']);
        }
      },
      error: () => {
        if (!this.isOnboarding) {
          this.router.navigate(['/onboarding']);
        }
      }
    });
  }

  onOrgChange(): void {
    if (!this.selectedOrgId) return;
    this.auth.setOrgId(this.selectedOrgId);
    this.refreshRuntimes();
  }

  refreshRuntimes(): void {
    this.loadingRuntime = true;
    this.api.getProviders().subscribe({
      next: (res) => {
        this.loadingRuntime = false;
        this.embedrouteStatus = res?.embedroute || null;
        this.ollamaStatus = res?.ollama || null;
        this.providers = res?.providers || [];
      },
      error: () => {
        this.loadingRuntime = false;
        this.embedrouteStatus = null;
        this.ollamaStatus = null;
        this.providers = [];
      }
    });
    this.api.getEmbedRouteLocalModels().subscribe({
      next: (res) => (this.localEmbedRouteModels = res?.models || []),
      error: () => (this.localEmbedRouteModels = [])
    });
  }

  pullOllama(): void {
    const model = this.ollamaPullModelName.trim();
    if (!model || this.isPullingOllama) return;
    this.isPullingOllama = true;
    this.api.pullOllamaModel(model).subscribe({
      next: () => {
        this.isPullingOllama = false;
        this.toast.push(`Pulled ${model} into Ollama`, 'success');
        this.refreshRuntimes();
      },
      error: (err) => {
        this.isPullingOllama = false;
        this.toast.push(err.error?.detail || 'Ollama pull failed', 'error');
      }
    });
  }

  loadLocalModel(): void {
    if (!this.selectedEmbedRouteModel || this.isLoadingModel) return;
    this.isLoadingModel = true;
    this.api.loadEmbedRouteModel(this.selectedEmbedRouteModel, this.embedRoutePrecision).subscribe({
      next: (res) => {
        this.isLoadingModel = false;
        this.toast.push(`Loaded ${res.model_id} (${res.weight_file})`, 'success');
        this.refreshRuntimes();
      },
      error: (err) => {
        this.isLoadingModel = false;
        this.toast.push(err.error?.detail || 'EmbedRoute model load failed', 'error');
      }
    });
  }

  createOrganization(): void {
    if (!this.newOrgName.trim()) return;
    this.isCreatingOrg = true;
    this.api.createOrganization(this.newOrgName).subscribe({
      next: (org) => {
        const createdOrgId = org.id || org.org_id || '';
        this.newOrgName = '';
        this.isCreatingOrg = false;
        this.selectedOrgId = createdOrgId;
        this.auth.setOrgId(createdOrgId || null);
        this.toast.push('Organization created', 'success');
        if (this.isOnboarding) {
          this.router.navigate(['/workspace']);
        } else {
          this.loadOrganizations();
        }
      },
      error: () => {
        this.isCreatingOrg = false;
        this.toast.push('Could not create organization', 'error');
      }
    });
  }

  joinOrganization(): void {
    if (!this.joinOrgId.trim() || !this.joinInviteCode.trim()) return;
    this.isJoiningOrg = true;
    this.joinErrorMessage = '';

    this.api.joinOrganization(this.joinOrgId.trim(), this.joinInviteCode.trim()).subscribe({
      next: () => {
        const orgId = this.joinOrgId.trim();
        this.joinOrgId = '';
        this.joinInviteCode = '';
        this.isJoiningOrg = false;
        this.selectedOrgId = orgId;
        this.auth.setOrgId(orgId);
        this.toast.push('Joined organization', 'success');
        if (this.isOnboarding) {
          this.router.navigate(['/workspace']);
        } else {
          this.loadOrganizations();
        }
      },
      error: (err) => {
        this.isJoiningOrg = false;
        this.joinErrorMessage = err.error?.detail || 'Failed to join organization. Check the ID and invite code.';
      }
    });
  }
}
