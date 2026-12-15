<script lang="ts">
	import {
		ArrowLeft,
		ArrowRight,
		Camera,
		CircleAlert,
		CircleCheck,
		Container,
		FileCheck2,
		Info,
		Link,
		LoaderCircle,
		LockKeyhole,
		Play,
		RotateCw,
		ShieldCheck,
		Square
	} from '@lucide/svelte';
	import { goto } from '$app/navigation';
	import { resolve } from '$app/paths';
	import {
		ApiError,
		authSession,
		Button,
		canAccessCapture,
		captureSessionClient,
		captureViewportClient,
		formatRecordTimestamp,
		TextInput,
		toSafeHttpUrl,
		type CaptureSession,
		type ScreenshotCaptureResult
	} from '#lib';

	let title = $state('');
	let targetUrl = $state('');
	let activeSession = $state<CaptureSession | null>(null);
	let screenshots = $state<ScreenshotCaptureResult[]>([]);
	let latestToast = $state<{ time: string; message: string } | null>(null);
	let actionError = $state<string | null>(null);

	let isStarting = $state(false);
	let isCapturingScreenshot = $state(false);
	let isFinishing = $state(false);
	let isInteracting = $state(false);
	let elapsedSeconds = $state(0);
	let hasLiveFrame = $state(false);
	let streamMode = $state<'idle' | 'connecting' | 'ws' | 'http'>('idle');
	let currentBrowserUrl = $state<string>('');
	let addressBarValue = $state<string>('');
	let canvasEl = $state<HTMLCanvasElement | null>(null);
	let activeSocket: WebSocket | null = null;
	let previewPaused = false;

	async function drawPreviewBlob(rawBlob: Blob) {
		const jpegBlob = rawBlob.type ? rawBlob : new Blob([rawBlob], { type: 'image/jpeg' });
		hasLiveFrame = true;
		const targetCanvas = canvasEl;
		if (!targetCanvas) return;
		const ctx = targetCanvas.getContext('2d');
		if (!ctx) return;

		if (typeof createImageBitmap === 'function') {
			try {
				const bitmap = await createImageBitmap(jpegBlob);
				ctx.drawImage(bitmap, 0, 0, targetCanvas.width, targetCanvas.height);
				bitmap.close();
				return;
			} catch {
				// Fall through to Image() decoder
			}
		}

		const objectUrl = URL.createObjectURL(jpegBlob);
		try {
			await new Promise<void>((resolveImg, rejectImg) => {
				const img = new Image();
				img.onload = () => {
					ctx.drawImage(img, 0, 0, targetCanvas.width, targetCanvas.height);
					resolveImg();
				};
				img.onerror = () => rejectImg(new Error('Falha ao decodificar frame JPEG'));
				img.src = objectUrl;
			});
		} finally {
			URL.revokeObjectURL(objectUrl);
		}
	}

	async function fetchLivePreviewFrame(recordId: string) {
		if (previewPaused) return;
		try {
			const response = await captureViewportClient.getPreviewFrame(recordId);
			await drawPreviewBlob(response.data.blob);
		} catch {
			// Preview temporarily unavailable (e.g. during screenshot/mock mode)
		}
	}

	async function sendInteraction(payload: Parameters<typeof captureViewportClient.interact>[1]) {
		if (!activeSession || isFinishing) return;
		if (activeSocket && activeSocket.readyState === WebSocket.OPEN) {
			activeSocket.send(JSON.stringify(payload));
			return;
		}
		if (isInteracting) return;
		isInteracting = true;
		try {
			const response = await captureViewportClient.interact(activeSession.recordId, payload);
			if (response.data.currentUrl) {
				currentBrowserUrl = response.data.currentUrl;
				addressBarValue = response.data.currentUrl;
			}
			await fetchLivePreviewFrame(activeSession.recordId);
		} catch (error) {
			if (error instanceof ApiError) {
				actionError = error.message;
			}
		} finally {
			isInteracting = false;
		}
	}

	function handleViewportClick(event: MouseEvent) {
		const target = event.currentTarget as HTMLCanvasElement | null;
		if (!target || !activeSession || isFinishing) return;
		target.focus();
		const rect = target.getBoundingClientRect();
		if (rect.width <= 0 || rect.height <= 0) return;
		const x = Math.round(((event.clientX - rect.left) / rect.width) * 1280);
		const y = Math.round(((event.clientY - rect.top) / rect.height) * 720);
		void sendInteraction({ action: 'click', x, y });
	}

	function handleViewportWheel(event: WheelEvent) {
		if (!activeSession || isFinishing) return;
		event.preventDefault();
		void sendInteraction({ action: 'scroll', delta_y: event.deltaY });
	}

	function handleViewportKeydown(event: KeyboardEvent) {
		if (!activeSession || isFinishing) return;
		const specialKeys = new Set([
			'Enter',
			'Backspace',
			'Tab',
			'Escape',
			'ArrowUp',
			'ArrowDown',
			'ArrowLeft',
			'ArrowRight',
			'Delete',
			'Home',
			'End',
			'PageUp',
			'PageDown'
		]);
		if (specialKeys.has(event.key)) {
			event.preventDefault();
			void sendInteraction({ action: 'press', key: event.key });
			return;
		}
		if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
			event.preventDefault();
			void sendInteraction({ action: 'type', text: event.key });
		}
	}

	function handleAddressBarSubmit(event: SubmitEvent) {
		event.preventDefault();
		if (!activeSession || isFinishing) return;
		let nextUrl = addressBarValue.trim();
		if (!nextUrl) return;
		if (!/^https?:\/\//i.test(nextUrl)) {
			nextUrl = `https://${nextUrl}`;
		}
		addressBarValue = nextUrl;
		void sendInteraction({ action: 'navigate', url: nextUrl });
	}

	$effect(() => {
		const session = activeSession;
		if (!session) {
			hasLiveFrame = false;
			streamMode = 'idle';
			currentBrowserUrl = '';
			addressBarValue = '';
			previewPaused = false;
			return;
		}

		currentBrowserUrl = session.targetUrl;
		addressBarValue = session.targetUrl;
		hasLiveFrame = false;
		previewPaused = false;
		let cancelled = false;
		let timeoutId: ReturnType<typeof setTimeout> | null = null;
		let fallbackStarted = false;

		const startHttpFallback = () => {
			if (fallbackStarted || cancelled || previewPaused) return;
			fallbackStarted = true;
			streamMode = 'http';
			const poll = async () => {
				if (cancelled || previewPaused) return;
				if (typeof document === 'undefined' || !document.hidden) {
					await fetchLivePreviewFrame(session.recordId);
				}
				if (!cancelled && !previewPaused) {
					timeoutId = setTimeout(() => {
						void poll();
					}, 650);
				}
			};
			void poll();
		};

		const wsUrl = captureViewportClient.getStreamWebSocketUrl(session.recordId);
		if (wsUrl && typeof WebSocket !== 'undefined') {
			streamMode = 'connecting';
			const ws = new WebSocket(wsUrl);
			ws.binaryType = 'blob';
			activeSocket = ws;

			ws.onopen = () => {
				if (!cancelled) {
					streamMode = 'ws';
				}
			};

			ws.onmessage = (event) => {
				if (cancelled || previewPaused) return;
				if (event.data instanceof Blob) {
					void drawPreviewBlob(event.data);
					return;
				}
				if (typeof event.data === 'string') {
					try {
						const msg = JSON.parse(event.data) as {
							type?: string;
							current_url?: string;
							detail?: string;
						};
						if (msg.type === 'url' && msg.current_url) {
							currentBrowserUrl = msg.current_url;
							addressBarValue = msg.current_url;
						} else if (msg.type === 'error' && msg.detail) {
							actionError = msg.detail;
						}
					} catch {
						// ignore malformed control frame
					}
				}
			};

			ws.onerror = () => {
				if (!cancelled && !previewPaused) {
					startHttpFallback();
				}
			};

			ws.onclose = () => {
				if (activeSocket === ws) {
					activeSocket = null;
				}
				if (!cancelled && !previewPaused) {
					startHttpFallback();
				}
			};

			return () => {
				cancelled = true;
				if (timeoutId !== null) {
					clearTimeout(timeoutId);
				}
				if (activeSocket === ws) {
					activeSocket = null;
				}
				ws.close();
			};
		}

		startHttpFallback();
		return () => {
			cancelled = true;
			if (timeoutId !== null) {
				clearTimeout(timeoutId);
			}
		};
	});

	$effect(() => {
		if (authSession.isAuthenticated && !canAccessCapture(authSession.orgRole)) {
			void goto(resolve('/(workspace)/records'), { replaceState: true });
		}
	});

	$effect(() => {
		if (!activeSession) {
			elapsedSeconds = 0;
			return;
		}

		const startedMs = Date.parse(activeSession.startedAt);
		const updateTimer = () => {
			if (!Number.isNaN(startedMs)) {
				elapsedSeconds = Math.max(0, Math.floor((Date.now() - startedMs) / 1000));
			} else {
				elapsedSeconds += 1;
			}
		};

		updateTimer();
		const intervalId = setInterval(updateTimer, 1000);
		return () => clearInterval(intervalId);
	});

	const formattedTimer = $derived.by(() => {
		const hours = String(Math.floor(elapsedSeconds / 3600)).padStart(2, '0');
		const minutes = String(Math.floor((elapsedSeconds % 3600) / 60)).padStart(2, '0');
		const seconds = String(elapsedSeconds % 60).padStart(2, '0');
		return `${hours}:${minutes}:${seconds}`;
	});

	const startedLabel = $derived.by(() => {
		if (!activeSession) return null;
		const parsed = formatRecordTimestamp(activeSession.startedAt);
		if (!parsed.date || !parsed.time) return null;
		return `${parsed.date} às ${parsed.time}`;
	});

	const latestScreenshot = $derived(
		screenshots.length > 0 ? screenshots[screenshots.length - 1] : null
	);
	const safeLatestScreenshotUrl = $derived(toSafeHttpUrl(latestScreenshot?.previewUrl));

	function validateStartForm(): string | null {
		if (!title.trim()) return 'Informe o título do registro de conteúdo.';
		const trimmedUrl = targetUrl.trim();
		if (!trimmedUrl) return 'Informe o endereço do site (URL alvo).';
		try {
			const parsed = new URL(trimmedUrl);
			if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') {
				return 'A URL alvo deve começar com http:// ou https://.';
			}
		} catch {
			return 'Informe uma URL válida (ex.: https://exemplo.com.br).';
		}
		return null;
	}

	async function handleStartCapture(event: SubmitEvent) {
		event.preventDefault();
		actionError = null;
		latestToast = null;

		const validationError = validateStartForm();
		if (validationError) {
			actionError = validationError;
			return;
		}

		isStarting = true;
		try {
			const response = await captureSessionClient.startCapture({
				titulo: title.trim(),
				url_alvo: targetUrl.trim()
			});
			activeSession = response.data;
			screenshots = [];
			if (response.data.creditBalance !== null) {
				authSession.setCreditBalance(response.data.creditBalance);
			} else if (authSession.creditBalance > 0) {
				authSession.setCreditBalance(
					Math.max(0, authSession.creditBalance - response.data.reservedCredits)
				);
			}
		} catch (error) {
			actionError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível iniciar a sessão de captura. Verifique se o capture-service (porta 3003) está ativo.';
		} finally {
			isStarting = false;
		}
	}

	async function handleCaptureScreenshot() {
		if (!activeSession || isCapturingScreenshot || isFinishing) return;
		actionError = null;
		isCapturingScreenshot = true;

		try {
			const response = await captureSessionClient.captureScreenshot(activeSession.recordId);
			screenshots = [...screenshots, response.data];
			const ts = formatRecordTimestamp(response.data.capturedAt);
			latestToast = {
				time: ts.time ?? formattedTimer,
				message: response.data.message
			};
		} catch (error) {
			actionError =
				error instanceof ApiError ? error.message : 'Não foi possível concluir a captura de tela.';
		} finally {
			isCapturingScreenshot = false;
		}
	}

	async function handleFinishCapture() {
		if (!activeSession || isFinishing) return;
		const recordId = activeSession.recordId;
		actionError = null;
		isFinishing = true;
		previewPaused = true;

		if (activeSocket) {
			try {
				activeSocket.close();
			} catch {
				// ignore socket close errors
			}
			activeSocket = null;
		}

		try {
			await captureSessionClient.finishCapture(recordId);
			activeSession = null;
			await goto(resolve('/(workspace)/records'));
		} catch (error) {
			previewPaused = false;
			actionError =
				error instanceof ApiError
					? error.message
					: 'Não foi possível finalizar a gravação de vídeo.';
		} finally {
			isFinishing = false;
		}
	}
</script>

<div class="flex flex-col gap-7">
	<div class="flex flex-col items-start justify-between gap-6 lg:flex-row">
		<div class="flex flex-col gap-2.25">
			<p class="text-xs text-on-white-tertiary">Área de trabalho / Novo Registro</p>
			<h1 class="text-[28px]! leading-tight! font-bold! text-on-white-main">Estúdio de captura</h1>
			<p class="text-sm leading-[150%] text-on-white-secondary">
				Registre o conteúdo em um navegador isolado e preserve a origem da evidência.
			</p>
		</div>

		{#if latestToast}
			<div
				role="status"
				class="flex w-full max-w-111 shrink-0 flex-row items-start gap-3 rounded-xl border border-shield-green-light bg-white p-4.25 shadow-[0px_8px_24px_0px_rgba(15,23,42,0.08)]"
			>
				<CircleCheck class="size-5.75 shrink-0 text-status-success" />
				<div class="flex min-w-0 flex-1 flex-col gap-1.75">
					<p class="text-[11px] font-medium text-status-success">
						SCREENSHOT SALVO • {latestToast.time}
					</p>
					<p class="text-xs leading-[160%] text-on-white-main">{latestToast.message}</p>
					<p class="text-[11px] text-on-white-tertiary">
						A gravação de vídeo continua nesta sessão.
					</p>
				</div>
			</div>
		{/if}
	</div>

	<!-- Capture Configuration Card -->
	<form
		class="flex flex-col gap-4.5 rounded-xl border border-card-border bg-white p-5.5"
		onsubmit={handleStartCapture}
	>
		<div class="flex flex-row flex-wrap items-center justify-between gap-2">
			<h2 class="text-[15px]! font-normal! text-on-white-main">
				Iniciar e Concluir Gravação / Captura de Tela
			</h2>
			{#if activeSession}
				<span
					class="inline-flex items-center rounded-md bg-status-processing-bg px-2.5 py-1.5 text-[11px] font-medium text-status-processing"
				>
					Sessão atual: {activeSession.recordId}
				</span>
			{/if}
		</div>

		<div class="flex flex-col gap-4.5 lg:flex-row lg:items-end">
			<TextInput
				wrapperClass="flex-1"
				label="Título do Registro do Conteúdo"
				type="text"
				placeholder="Oferta anunciada • Notebook Aurora 14"
				disabled={Boolean(activeSession) || isStarting}
				bind:value={title}
			/>

			<TextInput
				wrapperClass="flex-1"
				label="Endereço do Site (URL Alvo)"
				type="url"
				placeholder="https://loja.orbita.example/notebook-aurora-14"
				disabled={Boolean(activeSession) || isStarting}
				bind:value={targetUrl}
			>
				{#snippet trailing()}
					<Link class="size-4 text-on-white-tertiary" />
				{/snippet}
			</TextInput>

			<Button
				type="submit"
				variant="outline"
				class="shrink-0"
				disabled={Boolean(activeSession) || isStarting}
			>
				{#if isStarting}
					<LoaderCircle class="size-4 animate-spin" />
					Iniciando sessão...
				{:else}
					<Play class="size-4" />
					Iniciar Registro de Conteúdo
				{/if}
			</Button>
		</div>

		{#if actionError}
			<div
				role="alert"
				class="flex flex-row items-center gap-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-xs text-status-danger"
			>
				<CircleAlert class="size-4 shrink-0" />
				<span>{actionError}</span>
			</div>
		{/if}

		<div class="flex flex-row items-center gap-1.75 text-[11px] text-on-white-tertiary">
			<Info class="size-3.5 shrink-0" />
			{#if activeSession && startedLabel}
				<p>
					Registro iniciado em {startedLabel}. Os campos acima identificam a sessão em andamento.
				</p>
			{:else}
				<p>
					Ao iniciar, 1 crédito da carteira compartilhada da organização é reservado (estornado
					automaticamente em caso de falha na URL).
				</p>
			{/if}
		</div>
	</form>

	<!-- Isolated Browser Sandbox -->
	<section
		class="flex flex-col overflow-hidden rounded-xl border border-control-border bg-white"
		aria-label="Navegador isolado em sandbox"
	>
		<!-- Dark security bar -->
		<div
			class="flex min-h-12 flex-row flex-wrap items-center justify-between gap-3 bg-veridt-blue px-5 py-2.5 text-xs text-white"
		>
			<div class="flex flex-row items-center gap-2.25 font-semibold">
				<Container class="size-4.5 shrink-0 text-on-veridt-blue" />
				<span>Sandbox • Navegador headless na nuvem</span>
			</div>

			<div class="flex flex-row items-center gap-2 font-medium">
				<ShieldCheck class="size-4 shrink-0 text-shield-green" />
				{#if activeSession}
					<span>
						Sessão Isolada Ativa | Timer: {formattedTimer} | Crédito Reservado:
						{activeSession.reservedCredits}
					</span>
				{:else}
					<span class="text-on-veridt-blue">Aguardando início da sessão isolada</span>
				{/if}
			</div>
		</div>

		<!-- Browser toolbar -->
		<div
			class="flex h-12 flex-row items-center gap-4 border-b border-card-border bg-surface-subtle px-4.5"
		>
			<div class="flex flex-row items-center gap-1.5 text-on-white-tertiary">
				<button
					type="button"
					class="rounded p-1 transition-colors hover:bg-white hover:text-on-white-main disabled:opacity-40"
					disabled={!activeSession || isInteracting}
					aria-label="Voltar"
					onclick={() => void sendInteraction({ action: 'back' })}
				>
					<ArrowLeft class="size-4" />
				</button>
				<button
					type="button"
					class="rounded p-1 transition-colors hover:bg-white hover:text-on-white-main disabled:opacity-40"
					disabled={!activeSession || isInteracting}
					aria-label="Avançar"
					onclick={() => void sendInteraction({ action: 'forward' })}
				>
					<ArrowRight class="size-4" />
				</button>
				<button
					type="button"
					class="rounded p-1 transition-colors hover:bg-white hover:text-on-white-main disabled:opacity-40"
					disabled={!activeSession || isInteracting}
					aria-label="Recarregar página"
					onclick={() => void sendInteraction({ action: 'reload' })}
				>
					<RotateCw class="size-4 {isInteracting ? 'animate-spin' : ''}" />
				</button>
			</div>

			<form
				onsubmit={handleAddressBarSubmit}
				class="flex h-7.5 min-w-0 flex-1 flex-row items-center gap-2 rounded-md border border-card-border bg-white px-3"
			>
				<LockKeyhole class="size-3 shrink-0 text-on-white-tertiary" />
				{#if activeSession}
					<input
						type="text"
						bind:value={addressBarValue}
						disabled={isFinishing}
						aria-label="Endereço do navegador remoto"
						class="w-full min-w-0 bg-transparent text-[11px] text-on-white-secondary outline-none"
					/>
				{:else}
					<span class="truncate text-[11px] text-on-white-secondary">
						{targetUrl || 'https://'}
					</span>
				{/if}
			</form>

			<div class="flex shrink-0 flex-row items-center gap-2">
				{#if activeSession}
					<span
						class="inline-flex items-center gap-1.5 rounded-full px-2 py-0.5 text-[10px] font-medium {streamMode === 'ws'
							? 'bg-emerald-50 text-status-success'
							: streamMode === 'http'
								? 'bg-amber-50 text-amber-700'
								: 'bg-surface-canvas text-on-white-tertiary'}"
					>
						<span
							class="size-1.5 rounded-full {streamMode === 'ws'
								? 'bg-status-success'
								: streamMode === 'http'
									? 'bg-amber-500'
									: 'animate-pulse bg-on-white-tertiary'}"
						></span>
						{streamMode === 'ws'
							? 'Ao vivo (WS)'
							: streamMode === 'http'
								? 'Ao vivo (HTTP)'
								: 'Conectando...'}
					</span>
				{/if}
				<span class="font-mono text-[10px] text-on-white-tertiary">1280 × 720</span>
			</div>
		</div>

		<!-- Viewport -->
		<div
			class="flex min-h-96 flex-col items-center justify-center bg-surface-subtle/60 p-6 text-center"
		>
			{#if activeSession}
				<div class="relative flex w-full max-w-5xl flex-col gap-2">
					<div class="relative w-full overflow-hidden rounded-lg border border-card-border bg-white shadow-xs">
						<canvas
							bind:this={canvasEl}
							width="1280"
							height="720"
							tabindex="0"
							aria-label="Visualização ao vivo do navegador headless"
							onclick={handleViewportClick}
							onwheel={handleViewportWheel}
							onkeydown={handleViewportKeydown}
							oncontextmenu={(event) => event.preventDefault()}
							class="block aspect-video w-full cursor-pointer bg-white outline-none focus:ring-2 focus:ring-veridt-blue/30 select-none"
						></canvas>
						{#if !hasLiveFrame}
							<div
								class="absolute inset-0 flex flex-col items-center justify-center gap-3 bg-surface-subtle/90 p-6 text-center"
							>
								<LoaderCircle class="size-7 animate-spin text-status-processing" />
								<p class="text-sm font-semibold text-on-white-main">
									Conectando ao navegador headless isolado...
								</p>
								<p class="max-w-md text-xs leading-[160%] text-on-white-secondary">
									A sessão <span class="font-mono">{activeSession.recordId}</span> está gravando vídeo
									em sandbox para <span class="font-mono">{currentBrowserUrl || activeSession.targetUrl}</span>.
								</p>
							</div>
						{/if}
					</div>
					<p class="text-[11px] text-on-white-tertiary">
						Clique na página para interagir e digitar, role para navegar ou edite a URL acima.
					</p>
					{#if latestScreenshot}
						<div
							class="flex w-full flex-col gap-1 rounded-lg border border-shield-green-light bg-emerald-50 px-4 py-2.5 text-left"
						>
							<p class="text-[11px] font-semibold text-status-success">
								Último screenshot preservado:
								<span class="font-mono">{latestScreenshot.filename ?? 'captura.png'}</span>
							</p>
							{#if latestScreenshot.sha256}
								<p class="font-mono text-[10px] break-all text-on-white-secondary">
									SHA-256: {latestScreenshot.sha256}
								</p>
							{/if}
						</div>
					{/if}
				</div>
			{:else if safeLatestScreenshotUrl && latestScreenshot}
				<div class="flex w-full max-w-4xl flex-col gap-3">
					<img
						src={safeLatestScreenshotUrl}
						alt="Última captura da sessão em andamento"
						class="max-h-115 w-full rounded-lg border border-card-border bg-white object-contain"
					/>
					<p class="font-mono text-[10px] text-on-white-tertiary">
						SHA-256 na origem: {latestScreenshot.sha256}
					</p>
				</div>
			{:else}
				<div class="flex max-w-md flex-col items-center gap-3">
					<div
						class="flex size-12 items-center justify-center rounded-full bg-white text-on-white-tertiary shadow-xs"
					>
						<ShieldCheck class="size-6" />
					</div>
					<p class="text-sm font-semibold text-on-white-main">Pronto para iniciar a captura</p>
					<p class="text-xs leading-[160%] text-on-white-secondary">
						Preencha o título e a URL alvo acima e clique em
						<strong class="font-semibold text-on-white-main">Iniciar Registro de Conteúdo</strong>
						para abrir uma sessão isolada com gravação contínua.
					</p>
				</div>
			{/if}
		</div>

		<!-- Capture Dock -->
		<div
			class="flex flex-col items-start justify-between gap-4 border-t border-card-border bg-white p-5 sm:flex-row sm:items-center"
		>
			<div class="flex flex-col gap-1.75">
				<div class="flex flex-row items-center gap-1.75">
					<span
						class="size-1.75 rounded-full {activeSession
							? 'animate-pulse bg-status-processing'
							: 'bg-on-veridt-blue-muted'}"
					></span>
					<p class="text-xs text-on-white-main">
						{activeSession ? 'Gravação de vídeo em andamento' : 'Nenhuma gravação ativa'}
					</p>
				</div>
				<p class="text-[11px] text-on-white-tertiary">
					{#if activeSession}
						{screenshots.length}
						{screenshots.length === 1 ? 'imagem capturada' : 'imagens capturadas'} • arquivo da sessão
						ainda aberto
					{:else}
						Inicie uma sessão para habilitar captura de tela e encerramento do vídeo
					{/if}
				</p>
			</div>

			<div class="flex flex-row flex-wrap items-center gap-3">
				<Button
					type="button"
					variant="outline"
					disabled={!activeSession || isCapturingScreenshot || isFinishing}
					onclick={() => void handleCaptureScreenshot()}
				>
					{#if isCapturingScreenshot}
						<LoaderCircle class="size-4 animate-spin" />
						Capturando tela...
					{:else}
						<Camera class="size-4" />
						Capturar Tela e Concluir (Screenshot)
					{/if}
				</Button>

				<Button
					type="button"
					disabled={!activeSession || isFinishing || isCapturingScreenshot}
					onclick={() => void handleFinishCapture()}
				>
					{#if isFinishing}
						<LoaderCircle class="size-4 animate-spin" />
						Finalizando gravação...
					{:else}
						<Square class="size-4" />
						Concluir Gravação de Vídeo
					{/if}
				</Button>
			</div>
		</div>
	</section>

	<!-- Guidance Cards -->
	<div class="grid grid-cols-1 gap-5 md:grid-cols-2">
		<div
			class="flex flex-row items-start gap-2.75 rounded-lg border border-card-border bg-white p-4.25"
		>
			<Camera class="size-4.75 shrink-0 text-on-white-secondary" />
			<div class="flex flex-col gap-1.25">
				<p class="text-xs font-semibold text-on-white-main">Screenshot não encerra o vídeo</p>
				<p class="text-[11px] leading-[160%] text-on-white-tertiary">
					A ação conclui a captura da imagem. Encerre a gravação de vídeo para finalizar o registro
					completo.
				</p>
			</div>
		</div>

		<div
			class="flex flex-row items-start gap-2.75 rounded-lg border border-card-border bg-white p-4.25"
		>
			<FileCheck2 class="size-4.75 shrink-0 text-on-white-secondary" />
			<div class="flex flex-col gap-1.25">
				<p class="text-xs font-semibold text-on-white-main">Após concluir o registro</p>
				<p class="text-[11px] leading-[160%] text-on-white-tertiary">
					Acompanhe o processamento em Meus Registros. O relatório e o ZIP ficam disponíveis após a
					conclusão.
				</p>
			</div>
		</div>
	</div>
</div>
