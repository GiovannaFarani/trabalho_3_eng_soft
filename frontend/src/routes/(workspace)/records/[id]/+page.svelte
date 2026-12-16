<script lang="ts">
	import {
		ArrowLeft,
		BadgeCheck,
		Check,
		CircleAlert,
		CircleCheck,
		Clock3,
		Copy,
		Download,
		FileText,
		FingerprintPattern,
		Link,
		LoaderCircle,
		LockKeyhole,
		RefreshCw,
		ShieldCheck,
		Video
	} from '@lucide/svelte';
	import { resolve } from '$app/paths';
	import { page } from '$app/state';
	import {
		ApiError,
		authSession,
		Button,
		recordDetailsClient,
		recordExportClient,
		toSafeHttpUrl,
		type EvidenceRecordDetail
	} from '#lib';

	let record = $state<EvidenceRecordDetail | null>(null);
	let isLoading = $state(true);
	let loadError = $state<string | null>(null);
	let isDownloadingReport = $state(false);
	let isDownloadingZip = $state(false);
	let exportError = $state<string | null>(null);
	let copiedHash = $state(false);
	let loadedRecordId = $state<string | null>(null);

	const recordId = $derived(page.params.id ?? '');

	const statusBadgeStyles: Record<EvidenceRecordDetail['status'], { bg: string; text: string }> = {
		CONCLUIDO: { bg: 'bg-emerald-50', text: 'text-status-success' },
		PROCESSANDO: { bg: 'bg-status-processing-bg', text: 'text-status-processing' },
		INICIADO: { bg: 'bg-amber-50', text: 'text-status-warning' },
		'FALHA - Crédito Estornado': { bg: 'bg-red-50', text: 'text-status-danger' }
	};

	const cpfOabDisplay = $derived.by(() => {
		if (!record) return '—';
		const parts = [record.cpf, record.oab ? `OAB ${record.oab}` : null].filter(Boolean);
		return parts.length > 0 ? parts.join(' / ') : '—';
	});

	const preservedFilesCount = $derived(record ? record.images.length + (record.video ? 1 : 0) : 0);
	const safeVideoUrl = $derived(toSafeHttpUrl(record?.video?.previewUrl));

	async function loadDetails(id: string) {
		if (!id) return;
		isLoading = true;
		loadError = null;
		try {
			const response = await recordDetailsClient.getRecordDetails(id);
			record = response.data;
		} catch (error) {
			record = null;
			loadError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível carregar os detalhes deste registro no evidence-service.';
		} finally {
			isLoading = false;
		}
	}

	$effect(() => {
		if (!authSession.isAuthenticated || !recordId || loadedRecordId === recordId) return;
		loadedRecordId = recordId;
		void loadDetails(recordId);
	});

	$effect(() => {
		if (!recordId || !record || record.status !== 'PROCESSANDO') return;
		const id = recordId;
		const intervalId = setInterval(() => {
			void loadDetails(id);
		}, 5000);
		return () => clearInterval(intervalId);
	});

	function triggerBlobDownload(blob: Blob, filename: string) {
		if (typeof window === 'undefined' || typeof document === 'undefined') return;
		const url = URL.createObjectURL(blob);
		const anchor = document.createElement('a');
		anchor.href = url;
		anchor.download = filename;
		document.body.appendChild(anchor);
		anchor.click();
		anchor.remove();
		URL.revokeObjectURL(url);
	}

	async function handleDownloadBlobOrPresigned(blob: Blob, fallbackFilename: string) {
		if (blob.type.includes('application/json') || blob.size < 4096) {
			try {
				const text = await blob.text();
				const parsed = JSON.parse(text) as { download_url?: string; filename?: string };
				const safeUrl = toSafeHttpUrl(parsed.download_url);
				if (safeUrl && typeof window !== 'undefined') {
					window.open(safeUrl, '_blank', 'noopener,noreferrer');
					return;
				}
			} catch {
				// Not JSON — proceed with direct blob download
			}
		}
		triggerBlobDownload(blob, fallbackFilename);
	}

	async function handleDownloadReport() {
		if (!recordId || isDownloadingReport) return;
		exportError = null;
		isDownloadingReport = true;
		try {
			const response = await recordExportClient.downloadReport(recordId);
			await handleDownloadBlobOrPresigned(
				response.data.blob,
				response.data.filename ?? `relatorio_${recordId}.pdf`
			);
		} catch (error) {
			exportError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível gerar o relatório forense em PDF.';
		} finally {
			isDownloadingReport = false;
		}
	}

	async function handleDownloadZip() {
		if (!recordId || isDownloadingZip) return;
		exportError = null;
		isDownloadingZip = true;
		try {
			const response = await recordExportClient.downloadZip(recordId);
			await handleDownloadBlobOrPresigned(
				response.data.blob,
				response.data.filename ?? record?.archiveFilename ?? `veridt_evidencia_${recordId}.zip`
			);
		} catch (error) {
			exportError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível baixar o arquivo ZIP das evidências.';
		} finally {
			isDownloadingZip = false;
		}
	}

	async function copyPackageHash() {
		const hash = record?.packageSha256;
		if (!hash || typeof navigator === 'undefined' || !navigator.clipboard) return;
		try {
			await navigator.clipboard.writeText(hash);
			copiedHash = true;
			setTimeout(() => {
				copiedHash = false;
			}, 2000);
		} catch {
			copiedHash = false;
		}
	}
</script>

<div class="flex flex-col gap-7">
	<!-- Breadcrumb & Title -->
	<div class="flex flex-col gap-4.5">
		<div class="flex flex-row items-center gap-2 text-xs text-on-white-tertiary">
			<a
				href={resolve('/(workspace)/records')}
				class="inline-flex items-center gap-1.5 transition-colors hover:text-on-white-main hover:underline"
			>
				<ArrowLeft class="size-3.5" />
				<span>Meus Registros</span>
			</a>
			<span>/</span>
			<span class="font-mono">{recordId}</span>
			<span>/</span>
			<span>Detalhes</span>
		</div>

		<div class="flex flex-col items-start justify-between gap-4 lg:flex-row lg:items-center">
			<h1 class="text-[28px]! leading-tight! font-bold! text-on-white-main">
				Detalhes do Registro
			</h1>

			<div class="flex flex-row flex-wrap items-center gap-3">
				<Button
					type="button"
					variant="outline"
					disabled={!record || isDownloadingReport}
					onclick={() => void handleDownloadReport()}
				>
					{#if isDownloadingReport}
						<LoaderCircle class="size-4 animate-spin" />
						Gerando PDF...
					{:else}
						<FileText class="size-4" />
						Gerar Relatório do Registro (PDF)
					{/if}
				</Button>

				<Button
					type="button"
					disabled={!record || isDownloadingZip}
					onclick={() => void handleDownloadZip()}
				>
					{#if isDownloadingZip}
						<LoaderCircle class="size-4 animate-spin" />
						Preparando ZIP...
					{:else}
						<Download class="size-4" />
						Baixar Arquivo ZIP das Evidências
					{/if}
				</Button>
			</div>
		</div>

		{#if record}
			{@const badge = statusBadgeStyles[record.status]}
			<div class="flex flex-row flex-wrap items-center gap-3">
				<span
					class="inline-flex items-center gap-1.5 rounded-md px-2.5 py-1.5 text-[11px] font-medium {badge.bg} {badge.text}"
				>
					<CircleCheck class="size-3.25" />
					{record.status}
				</span>
				<p class="text-xs text-on-white-secondary">
					{#if record.endDate && record.endTime}
						Registro finalizado em {record.endDate} às {record.endTime} • Evidências disponíveis para
						consulta e exportação
					{:else}
						Registro iniciado em {record.startDate} às {record.startTime} • Em andamento
					{/if}
				</p>
			</div>
		{/if}
	</div>

	{#if exportError}
		<div
			role="alert"
			class="flex flex-row items-center gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-xs text-status-danger"
		>
			<CircleAlert class="size-4 shrink-0" />
			<span>{exportError}</span>
		</div>
	{/if}

	{#if isLoading}
		<div
			class="flex flex-col items-center justify-center gap-3 rounded-xl border border-card-border bg-white p-14 text-center"
		>
			<LoaderCircle class="size-5 animate-spin text-status-processing" />
			<p class="text-sm font-medium text-on-white-main">Carregando cadeia de custódia...</p>
			<p class="text-xs text-on-white-tertiary">
				Consultando metadados, selos criptográficos e prévias no serviço de evidências.
			</p>
		</div>
	{:else if loadError || !record}
		<div
			role="alert"
			class="flex flex-col items-center justify-center gap-3 rounded-xl border border-card-border bg-white p-14 text-center"
		>
			<CircleAlert class="size-5 text-status-danger" />
			<p class="text-sm font-medium text-on-white-main">
				Não foi possível exibir os detalhes do registro
			</p>
			<p class="max-w-md text-xs text-on-white-tertiary">
				{loadError ?? 'Registro não encontrado ou sem permissão de acesso.'}
			</p>
			<div class="flex flex-row items-center gap-2.5">
				<a
					href={resolve('/(workspace)/records')}
					class="inline-flex h-9 items-center justify-center rounded-lg border border-card-border bg-white px-3.5 text-xs font-semibold text-on-white-main transition-colors hover:bg-surface-subtle"
				>
					Voltar para Meus Registros
				</a>
				<Button
					type="button"
					variant="outline"
					size="sm"
					onclick={() => void loadDetails(recordId)}
				>
					<RefreshCw class="size-3.5" />
					Tentar novamente
				</Button>
			</div>
		</div>
	{:else}
		<!-- Chain of Custody Card (Apêndice A) -->
		<section
			class="flex flex-col gap-5.5 rounded-xl border border-card-border bg-white p-6"
			aria-label="Cadeia de Custódia"
		>
			<div class="flex flex-row flex-wrap items-center justify-between gap-2">
				<div class="flex flex-row items-center gap-2.5">
					<Link class="size-5 text-on-white-main" />
					<h2 class="text-[17px]! font-normal! text-on-white-main">Cadeia de Custódia</h2>
				</div>
				<p class="text-[11px] text-on-white-tertiary">Horários em Brasília (UTC−03:00)</p>
			</div>

			<div class="h-px w-full bg-card-border"></div>

			<div class="grid grid-cols-1 gap-6 sm:grid-cols-2 lg:grid-cols-4">
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">ID do Registro</p>
					<p class="font-mono text-xs font-medium text-on-white-main">{record.id}</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Correlation ID</p>
					<p class="font-mono text-xs font-medium break-all text-on-white-main">
						{record.correlationId ?? '—'}
					</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Usuário Responsável</p>
					<p class="text-[13px] font-medium text-on-white-main">
						{record.responsibleUser ?? '—'}
					</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">CPF / OAB</p>
					<p class="text-[13px] font-medium text-on-white-main">{cpfOabDisplay}</p>
				</div>
			</div>

			<div class="grid grid-cols-1 gap-6 md:grid-cols-2">
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Título do Registro</p>
					<p class="text-[13px] font-medium text-on-white-main">{record.title}</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">URL do Site Navegado</p>
					<p class="font-mono text-xs font-medium break-all text-on-white-main">{record.url}</p>
				</div>
			</div>

			<div class="grid grid-cols-1 gap-6 md:grid-cols-3">
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Data/Hora Início</p>
					<p class="text-[13px] font-medium text-on-white-main">
						{record.startDate} • {record.startTime}
					</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Data/Hora Fim</p>
					<p class="text-[13px] font-medium text-on-white-main">
						{record.endDate && record.endTime ? `${record.endDate} • ${record.endTime}` : '—'}
					</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Duração Total</p>
					<p class="text-[13px] font-medium text-on-white-main">
						{record.durationLabel ?? '—'}
					</p>
				</div>
			</div>

			<div class="grid grid-cols-1 gap-6 md:grid-cols-3">
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">
						Tipos de Dados Registrados &amp; Quantidade
					</p>
					<p class="text-[13px] font-medium text-on-white-main">
						{record.dataTypesSummary ?? '—'}
					</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Nome do Arquivo Gerado pelo Sistema</p>
					<p class="font-mono text-xs font-medium break-all text-on-white-main">
						{record.archiveFilename ?? '—'}
					</p>
				</div>
				<div class="flex flex-col gap-2">
					<p class="text-[11px] text-on-white-tertiary">Tamanho do Arquivo</p>
					<p class="text-[13px] font-medium text-on-white-main">
						{record.archiveSizeLabel ?? '—'}
					</p>
				</div>
			</div>
		</section>

		<!-- Forensic Integrity Card (ADR-006, ADR-016, ADR-020 / NR4) -->
		<section
			class="flex flex-col gap-4 rounded-xl border border-shield-green-light bg-emerald-50 p-6"
			aria-label="Integridade forense"
		>
			<div class="flex flex-row flex-wrap items-center justify-between gap-3">
				<div class="flex flex-row items-center gap-2.25">
					<FingerprintPattern class="size-5.25 text-on-white-main" />
					<h2 class="text-base! font-normal! text-on-white-main">Integridade forense</h2>
				</div>

				<div class="flex flex-row flex-wrap items-center gap-2">
					<span
						class="inline-flex items-center gap-1.5 rounded-md border border-shield-green-light bg-white px-2.5 py-1.5 text-[11px] font-medium text-status-success"
					>
						<ShieldCheck class="size-3.25" />
						{record.wormStatus}
					</span>
					<span
						class="inline-flex items-center gap-1.5 rounded-md border border-shield-green-light bg-white px-2.5 py-1.5 text-[11px] font-medium text-status-success"
					>
						<Clock3 class="size-3.25" />
						{record.tsaStatus ?? 'Carimbo do Tempo RFC 3161'}
					</span>
					<span
						class="inline-flex items-center gap-1.5 rounded-md border border-shield-green-light bg-white px-2.5 py-1.5 text-[11px] font-medium text-status-success"
					>
						<BadgeCheck class="size-3.25" />
						{record.padesStatus ??
							(record.padesSigned ? 'Assinatura Digital PAdES Ativa' : 'Assinatura Digital PAdES')}
					</span>
				</div>
			</div>

			<div class="flex flex-col gap-2">
				<p class="text-[11px] font-medium text-status-success">SHA-256 • PACOTE DE EVIDÊNCIAS</p>
				<div
					class="flex flex-row items-center justify-between gap-3 rounded-lg border border-shield-green-light bg-white p-3.5"
				>
					<p class="min-w-0 flex-1 font-mono text-sm break-all text-on-white-main">
						{record.packageSha256 ?? 'Hash disponível após consolidação do pacote.'}
					</p>
					{#if record.packageSha256}
						<Button
							type="button"
							variant="ghost"
							size="icon"
							aria-label="Copiar hash SHA-256"
							onclick={() => void copyPackageHash()}
						>
							{#if copiedHash}
								<Check class="size-4 text-status-success" />
							{:else}
								<Copy class="size-4 text-on-white-secondary" />
							{/if}
						</Button>
					{/if}
				</div>
			</div>

			<p class="text-[11px] leading-[160%] text-status-success">
				A impressão digital permite verificar a integridade do arquivo. O armazenamento WORM, o
				Carimbo do Tempo RFC 3161{record.tsaAuthority ? ` (${record.tsaAuthority})` : ''} e a Assinatura
				Digital PAdES garantem validade jurídica independente da infraestrutura de hospedagem.
			</p>
		</section>

		<!-- Evidence Gallery & Video Player -->
		<section class="flex flex-col gap-4.5" aria-label="Prévia das evidências">
			<div class="flex flex-row flex-wrap items-center justify-between gap-2">
				<div class="flex flex-col gap-1.5">
					<h2 class="text-[19px]! font-normal! text-on-white-main">Prévia das evidências</h2>
					<p class="text-xs text-on-white-tertiary">
						{record.images.length}
						{record.images.length === 1 ? 'imagem capturada' : 'imagens capturadas'} e
						{record.video ? '1 vídeo de navegação' : '0 vídeos de navegação'} vinculados a este registro.
					</p>
				</div>

				<span
					class="inline-flex items-center gap-1.5 rounded-md bg-emerald-50 px-2.5 py-1.5 text-[11px] font-medium text-status-success"
				>
					<LockKeyhole class="size-3.25" />
					{preservedFilesCount}
					{preservedFilesCount === 1 ? 'arquivo preservado' : 'arquivos preservados'}
				</span>
			</div>

			{#if record.images.length > 0}
				<div class="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
					{#each record.images as image (image.id)}
						{@const safeImageUrl = toSafeHttpUrl(image.previewUrl)}
						<article
							class="flex flex-col overflow-hidden rounded-xl border border-card-border bg-white"
						>
							<div
								class="flex h-5.5 flex-row items-center gap-1.25 bg-surface-subtle px-2.5 text-[8px] text-on-white-tertiary"
							>
								<span class="size-1 rounded-full bg-on-veridt-blue-muted"></span>
								<span class="truncate">{record.url}</span>
							</div>

							<div class="flex h-51 items-center justify-center bg-surface-subtle/50">
								{#if safeImageUrl}
									<img src={safeImageUrl} alt={image.filename} class="h-full w-full object-cover" />
								{:else}
									<span class="px-4 text-center text-[11px] text-on-white-tertiary">
										Prévia temporária indisponível
									</span>
								{/if}
							</div>

							<div class="flex flex-col gap-1.75 border-t border-card-border p-3.5">
								<div class="flex flex-row items-center justify-between gap-2">
									<p class="truncate font-mono text-[11px] font-medium text-on-white-main">
										{image.filename}
									</p>
									{#if image.sizeLabel}
										<p class="shrink-0 text-[10px] text-on-white-tertiary">{image.sizeLabel}</p>
									{/if}
								</div>
								<p class="text-[10px] text-on-white-tertiary">
									{image.capturedAtDate && image.capturedAtTime
										? `${image.capturedAtDate} • ${image.capturedAtTime}`
										: 'Timestamp preservado no manifesto'}
								</p>
							</div>
						</article>
					{/each}
				</div>
			{/if}

			<div class="grid grid-cols-1 gap-5 lg:grid-cols-3">
				<!-- Video Player -->
				<div
					class="flex flex-col overflow-hidden rounded-xl border border-card-border bg-veridt-blue lg:col-span-2"
				>
					<div
						class="flex flex-row items-center justify-between gap-2 border-b border-veridt-blue-border px-4 py-3 font-mono text-[11px] text-on-veridt-blue"
					>
						<span class="truncate">{record.video?.filename ?? 'Vídeo de navegação'}</span>
						<span class="shrink-0 text-on-veridt-blue-muted">
							{[record.video?.sizeLabel, record.video?.resolution].filter(Boolean).join(' • ') ||
								'WORM'}
						</span>
					</div>

					<div class="flex min-h-72 flex-1 items-center justify-center bg-black/40">
						{#if safeVideoUrl}
							<!-- svelte-ignore a11y_media_has_caption -->
							<video controls src={safeVideoUrl} class="max-h-96 w-full object-contain"></video>
						{:else}
							<div class="flex flex-col items-center gap-2.5 p-8 text-center text-on-veridt-blue">
								<Video class="size-8 text-on-veridt-blue-muted" />
								<p class="text-xs font-medium text-white">Prévia do vídeo indisponível</p>
								<p class="max-w-sm text-[11px] text-on-veridt-blue-muted">
									Baixe o pacote ZIP das evidências no topo para acessar o vídeo original preservado
									com hash SHA-256.
								</p>
							</div>
						{/if}
					</div>
				</div>

				<!-- Forensic Report Summary Card -->
				<aside
					class="flex flex-col gap-4.75 rounded-xl border border-card-border bg-white p-6"
					aria-label="Conteúdo do relatório forense e pacote ZIP"
				>
					<div class="flex flex-row items-center gap-2.5">
						<FileText class="size-5.5 text-on-white-main" />
						<h3 class="text-[17px]! font-normal! text-on-white-main">
							Relatório forense e pacote ZIP
						</h3>
					</div>

					<p class="text-xs leading-[160%] text-on-white-secondary">
						O PDF organiza os dados do registro com assinatura PAdES. O ZIP reúne os arquivos
						originais, o manifesto de integridade e o token RFC 3161.
					</p>

					<ul class="flex flex-col gap-3 text-[11px] text-on-white-secondary">
						<li class="flex flex-row items-center gap-2.25">
							<Check class="size-3.5 shrink-0 text-status-success" />
							<span>Identificação, origem e linha do tempo</span>
						</li>
						<li class="flex flex-row items-center gap-2.25">
							<Check class="size-3.5 shrink-0 text-status-success" />
							<span>Metadados e cadeia de custódia completa</span>
						</li>
						<li class="flex flex-row items-center gap-2.25">
							<Check class="size-3.5 shrink-0 text-status-success" />
							<span>Hash SHA-256, Carimbo RFC 3161 e Assinatura PAdES</span>
						</li>
						<li class="flex flex-row items-center gap-2.25">
							<Check class="size-3.5 shrink-0 text-status-success" />
							<span
								>{record.dataTypesSummary ?? `${preservedFilesCount} arquivo(s) preservados`}</span
							>
						</li>
					</ul>

					<p class="mt-auto text-[10px] leading-[160%] text-on-white-tertiary">
						Use as ações no topo para gerar o PDF ou baixar o ZIP. A exportação não altera os
						arquivos preservados.
					</p>
				</aside>
			</div>
		</section>
	{/if}
</div>
