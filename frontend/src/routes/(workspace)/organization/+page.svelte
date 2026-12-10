<script lang="ts">
	import {
		Building2,
		Check,
		ChevronDown,
		CircleAlert,
		LoaderCircle,
		Plus,
		ReceiptText,
		RefreshCw,
		Shield,
		Trash2,
		UserPlus,
		Users,
		Wallet
	} from '@lucide/svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { Select } from 'bits-ui';
	import {
		ApiError,
		authSession,
		Button,
		canAccessOrganization,
		creditLedgerClient,
		formatOrgRoleLabel,
		formatRecordTimestamp,
		formatTenantModeLabel,
		Label,
		organizationCreatorClient,
		organizationMembersClient,
		Tabs,
		TextInput,
		type CreditLedgerEntry,
		type OrganizationMember,
		type OrgRole,
		type TenantMode
	} from '#lib';

	const ORG_ROLE_OPTIONS: { value: OrgRole; label: string }[] = [
		{ value: 'ORG_ADMIN', label: 'Administrador (ORG_ADMIN)' },
		{ value: 'RECORDER', label: 'Operador de Captura (RECORDER)' },
		{ value: 'VIEWER', label: 'Auditor / Visualizador (VIEWER)' }
	];

	const TENANT_MODE_OPTIONS: { value: TenantMode; label: string }[] = [
		{ value: 'SHARED_POOL', label: 'Pool Compartilhado (RLS)' },
		{ value: 'DEDICATED_SILO', label: 'Silo Dedicado (Instituição Pública)' }
	];

	let activeTab = $state('members');
	let members = $state<OrganizationMember[]>([]);
	let ledgerEntries = $state<CreditLedgerEntry[]>([]);

	let isLoadingMembers = $state(true);
	let isLoadingLedger = $state(true);
	let membersError = $state<string | null>(null);
	let ledgerError = $state<string | null>(null);
	let feedbackMessage = $state<string | null>(null);
	let actionError = $state<string | null>(null);

	let inviteEmail = $state('');
	let inviteRole = $state<OrgRole>('RECORDER');
	let isInviting = $state(false);
	let updatingMemberId = $state<string | null>(null);
	let removingMemberId = $state<string | null>(null);

	let showCreateOrgForm = $state(false);
	let newOrgName = $state('');
	let newOrgTenantMode = $state<TenantMode>('SHARED_POOL');
	let isCreatingOrg = $state(false);
	let hasInitialized = $state(false);

	const inviteRoleLabel = $derived(
		ORG_ROLE_OPTIONS.find((item) => item.value === inviteRole)?.label ?? inviteRole
	);
	const newOrgTenantModeLabel = $derived(
		TENANT_MODE_OPTIONS.find((item) => item.value === newOrgTenantMode)?.label ?? newOrgTenantMode
	);

	$effect(() => {
		if (authSession.isAuthenticated && !canAccessOrganization(authSession.orgRole)) {
			void goto(resolve('/(workspace)/records'), { replaceState: true });
		}
	});

	async function loadOrganizationData() {
		isLoadingMembers = true;
		isLoadingLedger = true;
		membersError = null;
		ledgerError = null;

		const [membersResult, walletResult, ledgerResult] = await Promise.allSettled([
			organizationMembersClient.listMembers(),
			creditLedgerClient.getWalletSummary(),
			creditLedgerClient.listLedgerEntries()
		]);

		if (membersResult.status === 'fulfilled') {
			members = membersResult.value.data;
		} else {
			const err = membersResult.reason;
			membersError =
				err instanceof ApiError
					? err.message
					: 'Não foi possível carregar os membros da organização no core-service.';
		}
		isLoadingMembers = false;

		if (walletResult.status === 'fulfilled') {
			authSession.setCreditBalance(walletResult.value.data.balance);
		}

		if (ledgerResult.status === 'fulfilled') {
			ledgerEntries = ledgerResult.value.data;
		} else {
			const err = ledgerResult.reason;
			ledgerError =
				err instanceof ApiError
					? err.message
					: 'Não foi possível carregar o extrato compartilhado de créditos.';
		}
		isLoadingLedger = false;
	}

	$effect(() => {
		if (!authSession.isAuthenticated || hasInitialized) return;
		hasInitialized = true;
		void loadOrganizationData();
	});

	async function handleInviteMember(event: SubmitEvent) {
		event.preventDefault();
		actionError = null;
		feedbackMessage = null;

		const trimmedEmail = inviteEmail.trim();
		if (!trimmedEmail || !trimmedEmail.includes('@')) {
			actionError = 'Informe um e-mail válido para convidar o membro.';
			return;
		}

		isInviting = true;
		try {
			const response = await organizationMembersClient.inviteMember({
				email: trimmedEmail,
				org_role: inviteRole
			});
			members = [...members.filter((item) => item.userId !== response.data.userId), response.data];
			inviteEmail = '';
			feedbackMessage = `Convite enviado para ${response.data.email} com papel ${formatOrgRoleLabel(response.data.orgRole)}.`;
		} catch (error) {
			actionError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível adicionar ou convidar o membro.';
		} finally {
			isInviting = false;
		}
	}

	async function handleRoleChange(member: OrganizationMember, nextRole: OrgRole) {
		if (member.orgRole === nextRole || updatingMemberId) return;
		actionError = null;
		feedbackMessage = null;
		updatingMemberId = member.userId;

		try {
			const response = await organizationMembersClient.updateMemberRole(member.userId, {
				org_role: nextRole
			});
			members = members.map((item) => (item.userId === member.userId ? response.data : item));
			feedbackMessage = `Papel de ${member.name} atualizado para ${formatOrgRoleLabel(nextRole)}.`;
		} catch (error) {
			actionError =
				error instanceof ApiError ? error.message : 'Não foi possível atualizar o papel do membro.';
		} finally {
			updatingMemberId = null;
		}
	}

	async function handleRemoveMember(member: OrganizationMember) {
		if (member.userId === authSession.user?.id || removingMemberId) return;
		actionError = null;
		feedbackMessage = null;
		removingMemberId = member.userId;

		try {
			await organizationMembersClient.removeMember(member.userId);
			members = members.filter((item) => item.userId !== member.userId);
			feedbackMessage = `${member.name} foi removido(a) da organização e teve seus tokens revogados.`;
		} catch (error) {
			actionError =
				error instanceof ApiError ? error.message : 'Não foi possível remover o membro.';
		} finally {
			removingMemberId = null;
		}
	}

	async function handleCreateOrganization(event: SubmitEvent) {
		event.preventDefault();
		actionError = null;
		feedbackMessage = null;

		const trimmedName = newOrgName.trim();
		if (!trimmedName) {
			actionError = 'Informe o nome da nova organização.';
			return;
		}

		isCreatingOrg = true;
		try {
			const response = await organizationCreatorClient.createOrganization({
				nome: trimmedName,
				tipo: newOrgTenantMode === 'DEDICATED_SILO' ? 'PUBLIC_INSTITUTION' : 'LAW_FIRM',
				tenant_mode: newOrgTenantMode
			});
			authSession.updateOrganizationContext({
				org_id: response.data.id,
				org_name: response.data.name,
				org_role: 'ORG_ADMIN',
				tenant_mode: response.data.tenantMode
			});
			authSession.setCreditBalance(response.data.creditBalance);
			newOrgName = '';
			showCreateOrgForm = false;
			feedbackMessage = `Organização "${response.data.name}" criada com sucesso.`;
			await loadOrganizationData();
		} catch (error) {
			actionError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível criar a organização no core-service.';
		} finally {
			isCreatingOrg = false;
		}
	}

	function ledgerBadgeStyle(operation: string): string {
		switch (operation.toUpperCase()) {
			case 'PURCHASE':
			case 'ALLOCATION':
				return 'border-emerald-200 bg-emerald-50 text-status-success';
			case 'REFUND':
				return 'border-blue-200 bg-status-processing-bg text-status-processing';
			case 'DEBIT':
			default:
				return 'border-amber-200 bg-amber-50 text-status-warning';
		}
	}

	function formatLedgerOperation(operation: string): string {
		switch (operation.toUpperCase()) {
			case 'PURCHASE':
				return 'Compra';
			case 'ALLOCATION':
				return 'Alocação Contratual';
			case 'REFUND':
				return 'Estorno';
			case 'DEBIT':
				return 'Débito de Captura';
			default:
				return operation;
		}
	}

	function formatTimestampInline(iso: string): string {
		const parsed = formatRecordTimestamp(iso);
		if (!parsed.date || !parsed.time) return iso;
		return `${parsed.date} • ${parsed.time}`;
	}
</script>

<div class="flex flex-col gap-7">
	<div class="flex flex-col items-start justify-between gap-4 sm:flex-row sm:items-center">
		<div class="flex flex-col gap-2.25">
			<p class="text-xs text-on-white-tertiary">Área de trabalho / Organização &amp; Membros</p>
			<h1 class="text-[28px]! leading-tight! font-bold! text-on-white-main">
				Organização &amp; Membros
			</h1>
			<p class="text-sm leading-[150%] text-on-white-secondary">
				Gerencie os integrantes da organização, defina papéis RBAC e acompanhe o extrato
				compartilhado de créditos.
			</p>
		</div>

		<div class="flex flex-row items-center gap-2.5">
			<Button
				type="button"
				variant="outline"
				onclick={() => void loadOrganizationData()}
				disabled={isLoadingMembers || isLoadingLedger}
			>
				<RefreshCw class="size-4 {isLoadingMembers || isLoadingLedger ? 'animate-spin' : ''}" />
				Atualizar
			</Button>
			<Button type="button" onclick={() => (showCreateOrgForm = !showCreateOrgForm)}>
				<Plus class="size-4" />
				Nova Organização
			</Button>
		</div>
	</div>

	<!-- Summary Cards -->
	<section class="grid grid-cols-1 gap-4 md:grid-cols-3" aria-label="Resumo organizacional">
		<div
			class="flex flex-row items-start justify-between gap-4 rounded-xl border border-card-border bg-white p-5"
		>
			<div class="flex min-w-0 flex-col gap-2">
				<p class="text-xs text-on-white-secondary">Organização Atual</p>
				<p class="truncate text-lg font-semibold text-on-white-main">
					{authSession.orgName ?? 'Organização Pessoal'}
				</p>
				<span
					class="inline-flex w-fit items-center rounded-md border border-card-border bg-surface-subtle px-2 py-0.5 text-[10px] font-medium text-on-white-secondary"
				>
					{formatTenantModeLabel(authSession.tenantMode)}
				</span>
			</div>
			<Building2 class="size-5 shrink-0 text-on-white-tertiary" />
		</div>

		<div
			class="flex flex-row items-start justify-between gap-4 rounded-xl border border-card-border bg-white p-5"
		>
			<div class="flex flex-col gap-2">
				<p class="text-xs text-on-white-secondary">Membros Vinculados</p>
				<p class="text-[28px] leading-tight font-normal text-on-white-main">
					{String(members.length).padStart(2, '0')}
				</p>
				<p class="text-[10px] text-on-white-tertiary">
					Controle RBAC por papel organizacional (NR1)
				</p>
			</div>
			<Users class="size-5 shrink-0 text-status-processing" />
		</div>

		<div
			class="flex flex-row items-start justify-between gap-4 rounded-xl border border-card-border bg-white p-5"
		>
			<div class="flex flex-col gap-2">
				<p class="text-xs text-on-white-secondary">Carteira Compartilhada</p>
				<p class="text-[28px] leading-tight font-normal text-on-white-main">
					{authSession.creditBalance}
					<span class="text-sm text-on-white-tertiary">
						{authSession.creditBalance === 1 ? 'crédito' : 'créditos'}
					</span>
				</p>
				<p class="text-[10px] text-on-white-tertiary">
					Saldo ACID compartilhado entre todos os operadores (NR2)
				</p>
			</div>
			<Wallet class="size-5 shrink-0 text-status-success" />
		</div>
	</section>

	{#if showCreateOrgForm}
		<form
			class="flex flex-col gap-4 rounded-xl border border-card-border bg-white p-6"
			onsubmit={handleCreateOrganization}
		>
			<div class="flex flex-col gap-1">
				<h2 class="text-base! font-semibold! text-on-white-main">
					Criar Novo Escritório ou Instituição
				</h2>
				<p class="text-xs text-on-white-tertiary">
					Crie uma nova organização com carteira compartilhada e isolamento de tenant.
				</p>
			</div>

			<div class="grid grid-cols-1 gap-4 md:grid-cols-3 md:items-end">
				<TextInput
					label="Nome da Organização"
					type="text"
					placeholder="Escritório Silva & Associados"
					disabled={isCreatingOrg}
					bind:value={newOrgName}
				/>

				<div class="flex flex-col gap-1.75">
					<Label>Modo de Isolamento (ADR-017)</Label>
					<Select.Root
						type="single"
						value={newOrgTenantMode}
						items={TENANT_MODE_OPTIONS.map((opt) => ({ value: opt.value, label: opt.label }))}
						onValueChange={(value) => {
							if (value === 'SHARED_POOL' || value === 'DEDICATED_SILO') {
								newOrgTenantMode = value;
							}
						}}
					>
						<Select.Trigger
							aria-label="Modo de isolamento"
							class="inline-flex h-11 w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-card-border bg-white px-3 text-[13px] font-normal text-on-white-ink transition-colors hover:border-control-border focus:border-veridt-blue focus:ring-2 focus:ring-veridt-blue/15 focus:outline-none"
						>
							<span class="truncate">{newOrgTenantModeLabel}</span>
							<ChevronDown class="size-4 shrink-0 text-on-white-tertiary" />
						</Select.Trigger>
						<Select.Portal>
							<Select.Content
								sideOffset={6}
								class="z-50 w-(--bits-select-anchor-width) rounded-lg border border-card-border bg-white p-1 shadow-lg"
							>
								{#each TENANT_MODE_OPTIONS as opt (opt.value)}
									<Select.Item
										value={opt.value}
										label={opt.label}
										class="flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-xs text-on-white-ink outline-none data-highlighted:bg-surface-subtle"
									>
										{#snippet children({ selected })}
											<span>{opt.label}</span>
											{#if selected}
												<Check class="size-3.5 text-status-processing" />
											{/if}
										{/snippet}
									</Select.Item>
								{/each}
							</Select.Content>
						</Select.Portal>
					</Select.Root>
				</div>

				<div class="flex flex-row items-center gap-2.5">
					<Button type="submit" disabled={isCreatingOrg} class="flex-1">
						{#if isCreatingOrg}
							<LoaderCircle class="size-4 animate-spin" />
							Criando...
						{:else}
							Criar Organização
						{/if}
					</Button>
					<Button
						type="button"
						variant="outline"
						onclick={() => (showCreateOrgForm = false)}
						disabled={isCreatingOrg}
					>
						Cancelar
					</Button>
				</div>
			</div>
		</form>
	{/if}

	{#if feedbackMessage}
		<div
			role="status"
			class="flex flex-row items-center gap-2.5 rounded-xl border border-shield-green-light bg-emerald-50 px-4 py-3 text-xs text-status-success"
		>
			<Check class="size-4 shrink-0" />
			<span>{feedbackMessage}</span>
		</div>
	{/if}

	{#if actionError}
		<div
			role="alert"
			class="flex flex-row items-center gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-status-danger"
		>
			<CircleAlert class="size-4 shrink-0" />
			<span>{actionError}</span>
		</div>
	{/if}

	<!-- Main Card with Tabs -->
	<div class="overflow-hidden rounded-xl border border-card-border bg-white">
		<Tabs.Root bind:value={activeTab}>
			<Tabs.List class="px-6">
				<Tabs.Trigger class="py-4" value="members">
					<span class="inline-flex items-center gap-2">
						<Users class="size-4" />
						Membros da Organização
					</span>
				</Tabs.Trigger>
				<Tabs.Trigger class="py-4" value="ledger">
					<span class="inline-flex items-center gap-2">
						<ReceiptText class="size-4" />
						Extrato de Créditos
					</span>
				</Tabs.Trigger>
			</Tabs.List>

			<!-- Tab 1: Members -->
			<Tabs.Content value="members" class="flex flex-col gap-6 p-6">
				<form
					class="flex flex-col gap-4 rounded-xl border border-card-border bg-surface-subtle p-5"
					onsubmit={handleInviteMember}
				>
					<div class="flex flex-row items-center gap-2">
						<UserPlus class="size-4 text-on-white-main" />
						<h2 class="text-sm! font-semibold! text-on-white-main">Adicionar ou Convidar Membro</h2>
					</div>

					<div class="grid grid-cols-1 gap-4 md:grid-cols-3 md:items-end">
						<TextInput
							label="E-mail do Usuário"
							type="email"
							placeholder="operador@exemplo.com.br"
							autocomplete="email"
							disabled={isInviting}
							bind:value={inviteEmail}
						/>

						<div class="flex flex-col gap-1.75">
							<Label>Papel na Organização</Label>
							<Select.Root
								type="single"
								value={inviteRole}
								items={ORG_ROLE_OPTIONS.map((opt) => ({ value: opt.value, label: opt.label }))}
								onValueChange={(value) => {
									if (value === 'ORG_ADMIN' || value === 'RECORDER' || value === 'VIEWER') {
										inviteRole = value;
									}
								}}
							>
								<Select.Trigger
									aria-label="Papel na organização"
									class="inline-flex h-11 w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-card-border bg-white px-3 text-[13px] font-normal text-on-white-ink transition-colors hover:border-control-border focus:border-veridt-blue focus:ring-2 focus:ring-veridt-blue/15 focus:outline-none"
								>
									<span class="truncate">{inviteRoleLabel}</span>
									<ChevronDown class="size-4 shrink-0 text-on-white-tertiary" />
								</Select.Trigger>
								<Select.Portal>
									<Select.Content
										sideOffset={6}
										class="z-50 w-(--bits-select-anchor-width) rounded-lg border border-card-border bg-white p-1 shadow-lg"
									>
										{#each ORG_ROLE_OPTIONS as opt (opt.value)}
											<Select.Item
												value={opt.value}
												label={opt.label}
												class="flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-xs text-on-white-ink outline-none data-highlighted:bg-surface-subtle"
											>
												{#snippet children({ selected })}
													<span>{opt.label}</span>
													{#if selected}
														<Check class="size-3.5 text-status-processing" />
													{/if}
												{/snippet}
											</Select.Item>
										{/each}
									</Select.Content>
								</Select.Portal>
							</Select.Root>
						</div>

						<Button type="submit" disabled={isInviting}>
							{#if isInviting}
								<LoaderCircle class="size-4 animate-spin" />
								Enviando convite...
							{:else}
								<UserPlus class="size-4" />
								Adicionar / Convidar
							{/if}
						</Button>
					</div>
				</form>

				<!-- Members Table -->
				<div class="overflow-x-auto rounded-lg border border-card-border">
					<div class="min-w-190">
						<div
							class="flex flex-row items-center gap-4 border-b border-card-border bg-surface-subtle px-4 py-3.5 text-xs font-medium text-on-white-secondary"
						>
							<span class="flex-1">Membro</span>
							<span class="w-44 shrink-0">Perfil Profissional</span>
							<span class="w-60 shrink-0">Papel Organizacional (RBAC)</span>
							<span class="w-28 shrink-0 text-right">Ações</span>
						</div>

						{#if isLoadingMembers}
							<div
								class="flex flex-col items-center justify-center gap-2 p-10 text-xs text-on-white-tertiary"
							>
								<LoaderCircle class="size-4 animate-spin text-status-processing" />
								<span>Carregando membros da organização...</span>
							</div>
						{:else if membersError}
							<div
								role="alert"
								class="flex flex-col items-center justify-center gap-2 p-10 text-center text-xs text-on-white-tertiary"
							>
								<CircleAlert class="size-5 text-status-danger" />
								<p class="font-medium text-on-white-main">{membersError}</p>
							</div>
						{:else if members.length === 0}
							<div class="p-10 text-center text-xs text-on-white-tertiary">
								Nenhum membro encontrado nesta organização.
							</div>
						{:else}
							{#each members as member (member.userId)}
								{@const isCurrentUser = member.userId === authSession.user?.id}
								<div
									class="flex flex-row items-center gap-4 border-b border-card-border bg-white px-4 py-3.5 text-xs last:border-b-0 hover:bg-row-hover"
								>
									<div class="flex min-w-0 flex-1 flex-col gap-0.5">
										<div class="flex flex-row items-center gap-2">
											<span class="truncate font-semibold text-on-white-main">{member.name}</span>
											{#if isCurrentUser}
												<span
													class="rounded bg-surface-subtle px-1.5 py-0.5 text-[10px] text-on-white-tertiary"
												>
													Você
												</span>
											{/if}
										</div>
										<span class="truncate text-[11px] text-on-white-tertiary">{member.email}</span>
									</div>

									<div class="w-44 shrink-0 text-[11px] text-on-white-secondary">
										<p>{member.profileType === 'ADVOGADO' ? 'Advogado' : 'Usuário Comum'}</p>
										{#if member.oab}
											<p class="text-[10px] text-on-white-tertiary">OAB {member.oab}</p>
										{/if}
									</div>

									<div class="w-60 shrink-0">
										{#if isCurrentUser}
											<span
												class="inline-flex items-center gap-1.5 rounded-md border border-card-border bg-surface-subtle px-2.5 py-1.5 text-[11px] font-medium text-on-white-main"
											>
												<Shield class="size-3.25 text-status-processing" />
												{formatOrgRoleLabel(member.orgRole)}
											</span>
										{:else}
											<Select.Root
												type="single"
												value={member.orgRole}
												disabled={updatingMemberId === member.userId}
												items={ORG_ROLE_OPTIONS.map((opt) => ({
													value: opt.value,
													label: opt.label
												}))}
												onValueChange={(value) => {
													if (value === 'ORG_ADMIN' || value === 'RECORDER' || value === 'VIEWER') {
														void handleRoleChange(member, value);
													}
												}}
											>
												<Select.Trigger
													aria-label={`Alterar papel de ${member.name}`}
													class="inline-flex h-9 w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-card-border bg-white px-2.5 text-[11px] text-on-white-ink transition-colors hover:border-control-border disabled:cursor-not-allowed disabled:opacity-60"
												>
													<span class="truncate">{formatOrgRoleLabel(member.orgRole)}</span>
													<ChevronDown class="size-3.5 shrink-0 text-on-white-tertiary" />
												</Select.Trigger>
												<Select.Portal>
													<Select.Content
														sideOffset={6}
														class="z-50 w-(--bits-select-anchor-width) rounded-lg border border-card-border bg-white p-1 shadow-lg"
													>
														{#each ORG_ROLE_OPTIONS as opt (opt.value)}
															<Select.Item
																value={opt.value}
																label={opt.label}
																class="flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-xs text-on-white-ink outline-none data-highlighted:bg-surface-subtle"
															>
																{#snippet children({ selected })}
																	<span>{opt.label}</span>
																	{#if selected}
																		<Check class="size-3.5 text-status-processing" />
																	{/if}
																{/snippet}
															</Select.Item>
														{/each}
													</Select.Content>
												</Select.Portal>
											</Select.Root>
										{/if}
									</div>

									<div class="flex w-28 shrink-0 justify-end">
										<Button
											type="button"
											variant="ghost"
											size="sm"
											disabled={isCurrentUser || removingMemberId === member.userId}
											onclick={() => void handleRemoveMember(member)}
											class="text-status-danger hover:bg-red-50 hover:text-status-danger"
										>
											{#if removingMemberId === member.userId}
												<LoaderCircle class="size-3.5 animate-spin" />
											{:else}
												<Trash2 class="size-3.5" />
											{/if}
											Remover
										</Button>
									</div>
								</div>
							{/each}
						{/if}
					</div>
				</div>
			</Tabs.Content>

			<!-- Tab 2: Credit Ledger (NR2) -->
			<Tabs.Content value="ledger" class="flex flex-col gap-4 p-6">
				<div class="flex flex-col gap-1">
					<h2 class="text-sm! font-semibold! text-on-white-main">
						Extrato Imutável de Créditos (credit_ledger)
					</h2>
					<p class="text-xs text-on-white-tertiary">
						Registro auditável de compras, reservas de captura e estornos compensatórios da
						organização.
					</p>
				</div>

				<div class="overflow-x-auto rounded-lg border border-card-border">
					<div class="min-w-200">
						<div
							class="flex flex-row items-center gap-4 border-b border-card-border bg-surface-subtle px-4 py-3.5 text-xs font-medium text-on-white-secondary"
						>
							<span class="w-40 shrink-0">Data/Hora</span>
							<span class="w-36 shrink-0">Operação</span>
							<span class="w-28 shrink-0">Créditos</span>
							<span class="w-44 shrink-0">Responsável</span>
							<span class="flex-1">Descrição / Referência</span>
							<span class="w-24 shrink-0 text-right">Saldo Após</span>
						</div>

						{#if isLoadingLedger}
							<div
								class="flex flex-col items-center justify-center gap-2 p-10 text-xs text-on-white-tertiary"
							>
								<LoaderCircle class="size-4 animate-spin text-status-processing" />
								<span>Carregando extrato compartilhado...</span>
							</div>
						{:else if ledgerError}
							<div
								role="alert"
								class="flex flex-col items-center justify-center gap-2 p-10 text-center text-xs text-on-white-tertiary"
							>
								<CircleAlert class="size-5 text-status-danger" />
								<p class="font-medium text-on-white-main">{ledgerError}</p>
							</div>
						{:else if ledgerEntries.length === 0}
							<div class="p-10 text-center text-xs text-on-white-tertiary">
								Nenhuma movimentação registrada no extrato até o momento.
							</div>
						{:else}
							{#each ledgerEntries as entry (entry.id)}
								<div
									class="flex flex-row items-center gap-4 border-b border-card-border bg-white px-4 py-3.5 text-xs last:border-b-0 hover:bg-row-hover"
								>
									<span class="w-40 shrink-0 font-mono text-[11px] text-on-white-secondary">
										{formatTimestampInline(entry.createdAt)}
									</span>

									<div class="w-36 shrink-0">
										<span
											class="inline-flex items-center rounded-md border px-2 py-1 text-[10px] font-medium {ledgerBadgeStyle(
												entry.operation
											)}"
										>
											{formatLedgerOperation(entry.operation)}
										</span>
									</div>

									<span
										class="w-28 shrink-0 font-mono text-xs font-semibold {entry.amount >= 0
											? 'text-status-success'
											: 'text-status-danger'}"
									>
										{entry.amount >= 0 ? `+${entry.amount}` : entry.amount}
									</span>

									<span class="w-44 shrink-0 truncate text-on-white-main">{entry.actorName}</span>

									<div class="flex min-w-0 flex-1 flex-col gap-0.5">
										<span class="truncate text-on-white-secondary">{entry.reason}</span>
										{#if entry.referenceId}
											<span class="font-mono text-[10px] text-on-white-tertiary">
												Ref: {entry.referenceId}
											</span>
										{/if}
									</div>

									<span class="w-24 shrink-0 text-right font-mono text-on-white-secondary">
										{entry.balanceAfter !== null ? entry.balanceAfter : '—'}
									</span>
								</div>
							{/each}
						{/if}
					</div>
				</div>
			</Tabs.Content>
		</Tabs.Root>
	</div>
</div>
