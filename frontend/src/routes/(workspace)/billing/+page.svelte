<script lang="ts">
	import {
		Check,
		ChevronDown,
		CircleAlert,
		Clock3,
		Copy,
		ExternalLink,
		LoaderCircle,
		Mail,
		QrCode,
		RefreshCw,
		Search,
		ShieldCheck
	} from '@lucide/svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import { Select } from 'bits-ui';
	import {
		ApiError,
		authSession,
		billingOrdersClient,
		billingPackagesClient,
		BRAZILIAN_STATES,
		Button,
		canAccessBilling,
		creditLedgerClient,
		formatCep,
		formatCpfOrCnpj,
		formatCurrencyBrl,
		formatPhone,
		isValidCpfOrCnpjLength,
		Label,
		TextInput,
		toSafeHttpUrl,
		toSafeRasterDataUri,
		type CreditPackage,
		type PaymentMethod,
		type PaymentOrder
	} from '#lib';

	const DEFAULT_PACKAGES: CreditPackage[] = [
		{
			id: 'basico',
			name: 'Pacote Básico - 5 créditos',
			credits: 5,
			pricePerCredit: 19.9,
			totalPrice: 99.5,
			description: 'Para registros pontuais e primeiras capturas.'
		},
		{
			id: 'medio',
			name: 'Pacote Médio - 15 créditos',
			credits: 15,
			pricePerCredit: 16.9,
			totalPrice: 253.5,
			description: 'Mais flexibilidade para sua rotina de casos.'
		},
		{
			id: 'premium',
			name: 'Pacote Premium - 50 créditos',
			credits: 50,
			pricePerCredit: 13.9,
			totalPrice: 695.0,
			description: 'Volume para equipes e demandas recorrentes.'
		}
	];

	let packages = $state<CreditPackage[]>(DEFAULT_PACKAGES);
	let selectedPackageId = $state<string>('medio');
	let packagesLoading = $state(true);
	let packagesNotice = $state<string | null>(null);

	let fullName = $state(authSession.user?.nome ?? '');
	let email = $state(authSession.user?.email ?? '');
	let phone = $state('');
	let cpf = $state('');
	let cep = $state('');
	let neighborhood = $state('');
	let street = $state('');
	let number = $state('');
	let complement = $state('');
	let city = $state('');
	let stateCode = $state('BA');

	let paymentMethod = $state<PaymentMethod>('VERIDT_PIX');
	let formError = $state<string | null>(null);
	let isSubmittingOrder = $state(false);
	let activeOrder = $state<PaymentOrder | null>(null);
	let isCheckingOrder = $state(false);
	let copiedPix = $state(false);
	let hasLoadedPackages = $state(false);

	const selectedPackage = $derived(
		packages.find((pkg) => pkg.id === selectedPackageId) ?? packages[0] ?? DEFAULT_PACKAGES[1]
	);

	const projectedBalance = $derived(authSession.creditBalance + selectedPackage.credits);

	const selectedStateLabel = $derived(
		BRAZILIAN_STATES.find((item) => item.code === stateCode)?.label ?? 'Selecione o estado'
	);

	const safeQrCodeSrc = $derived(toSafeRasterDataUri(activeOrder?.pixQrCodeBase64));
	const safeMercadoPagoUrl = $derived(toSafeHttpUrl(activeOrder?.mercadoPagoUrl));

	$effect(() => {
		if (
			authSession.isAuthenticated &&
			!canAccessBilling(authSession.orgRole, authSession.billingGatewayEnabled)
		) {
			void goto(resolve('/(workspace)/records'), { replaceState: true });
		}
	});

	async function loadPackages() {
		packagesLoading = true;
		packagesNotice = null;
		try {
			const response = await billingPackagesClient.listPackages();
			if (response.data.length > 0) {
				packages = response.data;
				if (!packages.some((pkg) => pkg.id === selectedPackageId)) {
					selectedPackageId = packages[Math.min(1, packages.length - 1)].id;
				}
			}
		} catch (error) {
			packages = DEFAULT_PACKAGES;
			packagesNotice =
				error instanceof ApiError
					? `Catálogo padrão exibido (${error.message}).`
					: 'Não foi possível consultar os pacotes no servidor; exibindo catálogo padrão da Decisão D2.';
		} finally {
			packagesLoading = false;
		}
	}

	$effect(() => {
		if (!authSession.isAuthenticated || hasLoadedPackages) return;
		hasLoadedPackages = true;
		void loadPackages();
	});

	$effect(() => {
		const order = activeOrder;
		if (!order || order.status !== 'PENDING') return;

		const intervalId = setInterval(() => {
			void refreshOrderStatus(order.orderId);
		}, 5000);

		return () => clearInterval(intervalId);
	});

	function validateBillingForm(): string | null {
		if (!fullName.trim()) return 'Informe o nome completo para faturamento.';
		if (!email.trim() || !email.includes('@')) return 'Informe um e-mail válido.';
		if (phone.replace(/\D/g, '').length < 10) return 'Informe um telefone válido com DDD.';
		if (!isValidCpfOrCnpjLength(cpf)) {
			return 'Informe um CPF (11 dígitos) ou CNPJ (14 dígitos) válido.';
		}
		if (cep.replace(/\D/g, '').length !== 8) return 'Informe um CEP válido com 8 dígitos.';
		if (!neighborhood.trim()) return 'Informe o bairro.';
		if (!street.trim()) return 'Informe o endereço.';
		if (!number.trim()) return 'Informe o número do endereço.';
		if (!city.trim()) return 'Informe a cidade.';
		if (!stateCode.trim()) return 'Selecione o estado.';
		return null;
	}

	async function handleCreateOrder(event: SubmitEvent) {
		event.preventDefault();
		formError = null;

		const validationError = validateBillingForm();
		if (validationError) {
			formError = validationError;
			return;
		}

		const documentDigits = cpf.replace(/\D/g, '');
		isSubmittingOrder = true;
		try {
			const response = await billingOrdersClient.createOrder({
				package_id: selectedPackage.id,
				payment_method: paymentMethod,
				nome_completo: fullName.trim(),
				email: email.trim(),
				telefone: phone.trim(),
				cpf: cpf.trim(),
				cnpj: documentDigits.length === 14 ? cpf.trim() : null,
				cep: cep.trim(),
				endereco: street.trim(),
				numero: number.trim(),
				complemento: complement.trim(),
				bairro: neighborhood.trim(),
				cidade: city.trim(),
				estado: stateCode
			});

			activeOrder = response.data;
			if (response.data.status === 'PAID') {
				await syncWalletBalance(response.data.creditBalance);
			}
		} catch (error) {
			formError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível gerar o pedido de pagamento. Verifique se o core-service de cobrança está ativo.';
		} finally {
			isSubmittingOrder = false;
		}
	}

	async function syncWalletBalance(reportedBalance: number | null) {
		if (reportedBalance !== null) {
			authSession.setCreditBalance(reportedBalance);
			return;
		}
		try {
			const wallet = await creditLedgerClient.getWalletSummary();
			authSession.setCreditBalance(wallet.data.balance);
		} catch {
			authSession.setCreditBalance(authSession.creditBalance + selectedPackage.credits);
		}
	}

	async function refreshOrderStatus(orderId: string) {
		if (isCheckingOrder) return;
		isCheckingOrder = true;
		try {
			const response = await billingOrdersClient.getOrderStatus(orderId);
			activeOrder = response.data;
			if (response.data.status === 'PAID') {
				await syncWalletBalance(response.data.creditBalance);
			}
		} catch {
			// Keep polling silently until webhook confirms or user retries.
		} finally {
			isCheckingOrder = false;
		}
	}

	async function copyPixCode() {
		const code = activeOrder?.pixCopyPaste;
		if (!code || typeof navigator === 'undefined' || !navigator.clipboard) return;
		try {
			await navigator.clipboard.writeText(code);
			copiedPix = true;
			setTimeout(() => {
				copiedPix = false;
			}, 2000);
		} catch {
			copiedPix = false;
		}
	}
</script>

<div class="flex flex-col gap-7">
	<div class="flex flex-col gap-2.25">
		<p class="text-xs text-on-white-tertiary">Minha conta / Créditos</p>
		<h1 class="text-[28px]! leading-tight! font-bold! text-on-white-main">
			Comprar Créditos &amp; Pagamento
		</h1>
		<p class="text-sm leading-[150%] text-on-white-secondary">
			Escolha um pacote, confira os dados de faturamento e conclua seu pagamento com segurança.
		</p>
	</div>

	<!-- Step 01: Package Selection -->
	<section class="flex flex-col gap-4.5" aria-label="Escolha seu pacote">
		<div class="flex flex-row items-center gap-3">
			<div
				class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-veridt-blue text-xs text-white"
			>
				01
			</div>
			<div class="flex flex-col gap-0.75">
				<h2 class="text-[17px]! font-normal! text-on-white-main">Escolha seu pacote</h2>
				<p class="text-xs text-on-white-tertiary">
					1 crédito por registro de conteúdo. Todos os pacotes incluem preservação e acesso às
					evidências.
				</p>
			</div>
		</div>

		{#if packagesNotice}
			<p class="text-xs text-on-white-tertiary">{packagesNotice}</p>
		{/if}

		{#if packagesLoading && packages.length === 0}
			<div
				class="flex items-center justify-center gap-2 rounded-xl border border-card-border bg-white p-8 text-xs text-on-white-secondary"
			>
				<LoaderCircle class="size-4 animate-spin text-status-processing" />
				<span>Carregando pacotes de créditos...</span>
			</div>
		{:else}
			<div class="grid grid-cols-1 gap-4.5 lg:grid-cols-3">
				{#each packages as pkg (pkg.id)}
					{@const isSelected = pkg.id === selectedPackage.id}
					<button
						type="button"
						onclick={() => {
							selectedPackageId = pkg.id;
							activeOrder = null;
						}}
						class="flex cursor-pointer flex-col gap-4.25 rounded-xl bg-white p-5.5 text-left transition-colors {isSelected
							? 'border-2 border-veridt-blue'
							: 'border border-card-border hover:border-control-border'}"
					>
						<div class="flex w-full flex-row items-center justify-between gap-2">
							<span class="text-[13px] text-on-white-main">{pkg.name}</span>
							<span
								class="size-4.25 shrink-0 rounded-full {isSelected
									? 'border-5 border-veridt-blue'
									: 'border border-on-veridt-blue-muted'}"
							></span>
						</div>

						<div class="flex w-full flex-row items-end justify-between gap-2">
							<div class="flex flex-row items-baseline gap-1.5">
								<span class="text-[33px] leading-none font-bold text-on-white-main">
									{pkg.credits}
								</span>
								<span class="text-[13px] text-on-white-tertiary">créditos</span>
							</div>

							<div class="flex flex-col items-end gap-0.75">
								<span class="text-lg leading-none text-on-white-main">
									{formatCurrencyBrl(pkg.pricePerCredit)}
								</span>
								<span class="text-[11px] text-on-white-tertiary">por crédito</span>
							</div>
						</div>

						<p class="text-xs leading-[150%] text-on-white-secondary">{pkg.description}</p>

						<div class="flex flex-row items-center gap-1.5">
							<ShieldCheck class="size-3.5 shrink-0 text-status-success" />
							<span class="text-[11px] text-on-white-secondary">
								SHA-256, WORM e relatório em PDF
							</span>
						</div>

						<div class="h-px w-full bg-card-border"></div>

						<div class="flex w-full flex-row items-center justify-between gap-2">
							<span class="text-[13px] font-semibold text-on-white-main">
								Total {formatCurrencyBrl(pkg.totalPrice)}
							</span>
							<span class="text-xs {isSelected ? 'text-on-white-main' : 'text-on-white-tertiary'}">
								{isSelected ? 'Selecionado ✓' : 'Selecionar pacote'}
							</span>
						</div>
					</button>
				{/each}
			</div>
		{/if}
	</section>

	<form class="flex flex-col gap-7" onsubmit={handleCreateOrder}>
		<!-- Step 02: Billing Details (Apêndice A) -->
		<section
			class="flex flex-col gap-5 rounded-xl border border-card-border bg-white p-6"
			aria-label="Dados de Faturamento"
		>
			<div class="flex flex-row items-center gap-3">
				<div
					class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-veridt-blue text-xs text-white"
				>
					02
				</div>
				<div class="flex flex-col gap-0.75">
					<h2 class="text-[17px]! font-normal! text-on-white-main">Dados de Faturamento</h2>
					<p class="text-xs text-on-white-tertiary">
						Dados utilizados para identificar sua compra e enviar a confirmação.
					</p>
				</div>
			</div>

			<div class="grid grid-cols-1 gap-4.5 md:grid-cols-3">
				<TextInput
					label="Nome Completo"
					type="text"
					placeholder="Fulano da Silva"
					autocomplete="name"
					bind:value={fullName}
				/>
				<TextInput
					label="E-mail"
					type="email"
					placeholder="fulano@exemplo.com.br"
					autocomplete="email"
					bind:value={email}
				/>
				<TextInput
					label="Telefone"
					type="tel"
					placeholder="(71) 99984-2760"
					autocomplete="tel"
					value={phone}
					oninput={(event) => {
						phone = formatPhone(event.currentTarget.value);
					}}
				/>
			</div>

			<div class="grid grid-cols-1 gap-4.5 md:grid-cols-3">
				<TextInput
					label="CPF / CNPJ"
					type="text"
					placeholder="123.456.789-09 ou 12.345.678/0001-99"
					value={cpf}
					oninput={(event) => {
						cpf = formatCpfOrCnpj(event.currentTarget.value);
					}}
				/>
				<TextInput
					label="CEP"
					type="text"
					placeholder="41820-020"
					autocomplete="postal-code"
					value={cep}
					oninput={(event) => {
						cep = formatCep(event.currentTarget.value);
					}}
				>
					{#snippet trailing()}
						<Search class="size-4 text-on-white-tertiary" />
					{/snippet}
				</TextInput>
				<TextInput
					label="Bairro"
					type="text"
					placeholder="Caminho das Árvores"
					bind:value={neighborhood}
				/>
			</div>

			<div class="grid grid-cols-1 gap-4.5 md:grid-cols-4">
				<TextInput
					wrapperClass="md:col-span-2"
					label="Endereço"
					type="text"
					placeholder="Avenida Tancredo Neves"
					autocomplete="street-address"
					bind:value={street}
				/>
				<TextInput label="Número" type="text" placeholder="620" bind:value={number} />
				<TextInput label="Complemento" type="text" placeholder="Sala 804" bind:value={complement} />
			</div>

			<div class="grid grid-cols-1 gap-4.5 md:grid-cols-2">
				<TextInput label="Cidade" type="text" placeholder="Salvador" bind:value={city} />

				<div class="flex flex-col gap-1.75">
					<Label>Estado</Label>
					<Select.Root
						type="single"
						value={stateCode}
						items={BRAZILIAN_STATES.map((item) => ({ value: item.code, label: item.label }))}
						onValueChange={(value) => {
							if (value) stateCode = value;
						}}
					>
						<Select.Trigger
							aria-label="Estado"
							class="inline-flex h-11 w-full cursor-pointer items-center justify-between gap-2 rounded-lg border border-card-border bg-white px-3 text-[13px] font-normal text-on-white-ink transition-colors hover:border-control-border focus:border-veridt-blue focus:ring-2 focus:ring-veridt-blue/15 focus:outline-none"
						>
							<span class="truncate">{selectedStateLabel}</span>
							<ChevronDown class="size-4 shrink-0 text-on-white-tertiary" />
						</Select.Trigger>
						<Select.Portal>
							<Select.Content
								sideOffset={6}
								class="z-50 max-h-64 w-(--bits-select-anchor-width) overflow-y-auto rounded-lg border border-card-border bg-white p-1 shadow-lg"
							>
								{#each BRAZILIAN_STATES as item (item.code)}
									<Select.Item
										value={item.code}
										label={item.label}
										class="flex cursor-pointer items-center justify-between rounded-md px-2.5 py-2 text-xs text-on-white-ink outline-none data-highlighted:bg-surface-subtle"
									>
										{#snippet children({ selected })}
											<span>{item.label}</span>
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
			</div>
		</section>

		<!-- Step 03: Payment -->
		<section
			class="flex flex-col gap-5 rounded-xl border border-card-border bg-white p-6"
			aria-label="Pagamento"
		>
			<div class="flex flex-row items-center gap-3">
				<div
					class="flex size-8 shrink-0 items-center justify-center rounded-lg bg-veridt-blue text-xs text-white"
				>
					03
				</div>
				<div class="flex flex-col gap-0.75">
					<h2 class="text-[17px]! font-normal! text-on-white-main">Pagamento</h2>
					<p class="text-xs text-on-white-tertiary">
						Seu pedido está pronto. Escolha o método de pagamento para adicionar créditos à sua
						organização.
					</p>
				</div>
			</div>

			<div class="flex flex-row items-center gap-7 border-b border-card-border">
				<button
					type="button"
					onclick={() => {
						paymentMethod = 'VERIDT_PIX';
						activeOrder = null;
					}}
					class="flex h-11.25 cursor-pointer flex-row items-center gap-2 border-b-2 text-[13px] transition-colors {paymentMethod ===
					'VERIDT_PIX'
						? 'border-veridt-blue font-medium text-on-white-main'
						: 'border-transparent text-on-white-tertiary hover:text-on-white-main'}"
				>
					<QrCode class="size-4.25" />
					<span>PIX na Plataforma Veridt</span>
				</button>
				<button
					type="button"
					onclick={() => {
						paymentMethod = 'MERCADO_PAGO';
						activeOrder = null;
					}}
					class="flex h-11.25 cursor-pointer flex-row items-center gap-2 border-b-2 text-[13px] transition-colors {paymentMethod ===
					'MERCADO_PAGO'
						? 'border-veridt-blue font-medium text-on-white-main'
						: 'border-transparent text-on-white-tertiary hover:text-on-white-main'}"
				>
					<span>Mercado Pago</span>
				</button>
			</div>

			{#if formError}
				<div
					role="alert"
					class="flex flex-row items-center gap-2.5 rounded-lg border border-red-200 bg-red-50 px-3.5 py-2.5 text-xs text-status-danger"
				>
					<CircleAlert class="size-4 shrink-0" />
					<span>{formError}</span>
				</div>
			{/if}

			<div class="flex flex-col gap-7.5 lg:flex-row lg:items-start">
				{#if paymentMethod === 'VERIDT_PIX'}
					<div class="flex flex-1 flex-col gap-6 sm:flex-row sm:items-start">
						<div class="flex w-49 shrink-0 flex-col items-center gap-2">
							{#if safeQrCodeSrc}
								<img
									src={safeQrCodeSrc}
									alt="QR Code PIX para pagamento"
									class="size-45 rounded-lg border border-card-border bg-white object-contain p-2"
								/>
							{:else}
								<div
									class="flex size-45 flex-col items-center justify-center gap-2 rounded-lg border border-dashed border-control-border bg-surface-subtle p-4 text-center"
								>
									<QrCode class="size-10 text-on-white-tertiary" />
									<span class="text-[11px] text-on-white-tertiary">
										Gere o pedido para emitir o QR Code PIX
									</span>
								</div>
							{/if}
							<p class="text-[10px] text-on-white-tertiary">
								{activeOrder ? `Pedido ${activeOrder.orderId}` : 'Aguardando geração do pedido'}
							</p>
						</div>

						<div class="flex min-w-0 flex-1 flex-col gap-3.75">
							<h3 class="text-base! font-normal! text-on-white-main">
								Escaneie o QR Code no seu banco
							</h3>
							<p class="text-xs leading-[160%] text-on-white-secondary">
								Ou copie o código abaixo e use a opção “PIX Copia e Cola”. Confira o valor de
								<strong class="font-semibold text-on-white-main">
									{formatCurrencyBrl(selectedPackage.totalPrice)}
								</strong>
								antes de confirmar.
							</p>

							{#if activeOrder?.pixCopyPaste}
								<div class="flex flex-col gap-1.75">
									<p class="text-xs font-semibold text-on-white-secondary">
										Código PIX Copia e Cola
									</p>
									<div
										class="flex flex-row items-center gap-3 rounded-lg border border-card-border bg-surface-subtle p-3"
									>
										<p
											class="min-w-0 flex-1 font-mono text-[10px] leading-[160%] break-all text-on-white-secondary"
										>
											{activeOrder.pixCopyPaste}
										</p>
										<Button
											type="button"
											variant="outline"
											size="sm"
											onclick={() => void copyPixCode()}
										>
											{#if copiedPix}
												<Check class="size-4 text-status-success" />
												Copiado
											{:else}
												<Copy class="size-4" />
												Copiar
											{/if}
										</Button>
									</div>
								</div>

								<div class="flex flex-row flex-wrap items-center gap-3">
									{#if activeOrder?.status === 'PAID'}
										<span
											class="inline-flex items-center gap-1.5 rounded-md bg-emerald-50 px-2.5 py-1.5 text-[11px] font-medium text-status-success"
										>
											<Check class="size-3.25" />
											Pagamento confirmado • Créditos liberados
										</span>
									{:else}
										<span
											class="inline-flex items-center gap-1.5 rounded-md bg-amber-50 px-2.5 py-1.5 text-[11px] text-status-warning"
										>
											<Clock3 class="size-3.25" />
											Aguardando pagamento
										</span>
										<Button
											type="button"
											variant="outline"
											size="sm"
											disabled={isCheckingOrder}
											onclick={() => activeOrder && void refreshOrderStatus(activeOrder.orderId)}
										>
											<RefreshCw class="size-3.5 {isCheckingOrder ? 'animate-spin' : ''}" />
											Verificar status
										</Button>
									{/if}
								</div>
							{:else}
								<div>
									<Button type="submit" disabled={isSubmittingOrder}>
										{#if isSubmittingOrder}
											<LoaderCircle class="size-4 animate-spin" />
											Gerando cobrança PIX...
										{:else}
											<QrCode class="size-4" />
											Gerar QR Code PIX
										{/if}
									</Button>
								</div>
							{/if}
						</div>
					</div>
				{:else}
					<div class="flex min-w-0 flex-1 flex-col gap-4">
						<h3 class="text-base! font-normal! text-on-white-main">Pagamento via Mercado Pago</h3>
						<p class="text-xs leading-[160%] text-on-white-secondary">
							Crie seu pedido para gerar o link seguro de checkout do Mercado Pago no valor de
							<strong class="font-semibold text-on-white-main">
								{formatCurrencyBrl(selectedPackage.totalPrice)}
							</strong>.
						</p>

						{#if safeMercadoPagoUrl}
							<div class="flex flex-row flex-wrap items-center gap-3">
								<a
									href={safeMercadoPagoUrl}
									target="_blank"
									rel="noopener noreferrer"
									class="inline-flex h-11.5 cursor-pointer items-center justify-center gap-2.25 rounded-lg border border-transparent bg-veridt-blue px-4.5 text-[13px] font-semibold text-white transition-colors duration-150 hover:bg-veridt-blue/90 focus-visible:ring-2 focus-visible:ring-veridt-blue/30 focus-visible:outline-none [&_svg]:shrink-0"
								>
									<span>Ir para Mercado Pago</span>
									<ExternalLink class="size-4" />
								</a>
								<Button
									type="button"
									variant="outline"
									disabled={isCheckingOrder}
									onclick={() => activeOrder && void refreshOrderStatus(activeOrder.orderId)}
								>
									<RefreshCw class="size-4 {isCheckingOrder ? 'animate-spin' : ''}" />
									Atualizar status
								</Button>
							</div>
							{#if activeOrder?.status === 'PAID'}
								<span
									class="inline-flex w-fit items-center gap-1.5 rounded-md bg-emerald-50 px-2.5 py-1.5 text-[11px] font-medium text-status-success"
								>
									<Check class="size-3.25" />
									Pagamento confirmado • Saldo atualizado
								</span>
							{/if}
						{:else}
							<div>
								<Button type="submit" disabled={isSubmittingOrder}>
									{#if isSubmittingOrder}
										<LoaderCircle class="size-4 animate-spin" />
										Gerando checkout...
									{:else}
										<ExternalLink class="size-4" />
										Gerar link no Mercado Pago
									{/if}
								</Button>
							</div>
						{/if}
					</div>
				{/if}

				<!-- Order Summary -->
				<aside
					class="flex w-full shrink-0 flex-col gap-4 rounded-lg bg-surface-subtle p-5 lg:w-70.5"
					aria-label="Resumo do pedido"
				>
					<p class="text-xs text-on-white-main">RESUMO DO PEDIDO</p>

					<div class="flex flex-row items-start justify-between gap-2 text-xs">
						<span class="text-on-white-secondary">{selectedPackage.name.split(' - ')[0]}</span>
						<span class="font-semibold text-on-white-main">
							{selectedPackage.credits} créditos
						</span>
					</div>

					<div class="h-px w-full bg-card-border"></div>

					<div class="flex flex-row items-baseline justify-between gap-2">
						<span class="text-xs text-on-white-secondary">Total a pagar</span>
						<span class="text-[23px] font-bold text-on-white-main">
							{formatCurrencyBrl(selectedPackage.totalPrice)}
						</span>
					</div>

					<p class="text-[11px] text-on-white-tertiary">
						Saldo após confirmação: {projectedBalance} créditos
					</p>
				</aside>
			</div>

			<div
				class="flex flex-row items-center gap-2.5 rounded-lg bg-status-processing-bg px-3.5 py-3.5 text-xs text-blue-800"
			>
				<Mail class="size-4.5 shrink-0" />
				<p>A confirmação do pagamento e liberação dos créditos será enviada para o seu e-mail.</p>
			</div>
		</section>
	</form>
</div>
