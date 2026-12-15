import { authSession } from '../auth/session.svelte.ts';
import {
	createHttpClient,
	type ApiResponse,
	type BlobPayload,
	type HttpBlobClient,
	type HttpGetClient,
	type RequestOptions
} from './httpClient.ts';

export type BackendRecordStatus = 'INICIADO' | 'PROCESSANDO' | 'CONCLUIDO' | 'FALHA';

export type EvidenceRecordStatus =
	'INICIADO' | 'PROCESSANDO' | 'CONCLUIDO' | 'FALHA - Crédito Estornado';

export interface EvidenceRecordDto {
	id: string;
	titulo: string;
	url_alvo: string;
	data_hora_inicio: string;
	data_hora_fim: string | null;
	detalhes_resumo: string;
	status: BackendRecordStatus;
	created_by_name?: string | null;
}

export interface EvidenceRecord {
	id: string;
	title: string;
	url: string;
	startDate: string;
	startTime: string;
	endDate: string | null;
	endTime: string | null;
	detailsSummary: string;
	detailsMeta: string;
	status: EvidenceRecordStatus;
	createdByName: string | null;
}

export interface EvidenceArtifactDto {
	id: string;
	type?: 'IMAGE' | 'VIDEO' | 'SCREENSHOT' | (string & {});
	tipo?: 'IMAGE' | 'VIDEO' | 'SCREENSHOT' | (string & {});
	filename?: string;
	nome_arquivo?: string;
	size_bytes?: number | null;
	tamanho_bytes?: number | null;
	size_label?: string | null;
	captured_at?: string | null;
	sha256?: string | null;
	sha256_hash?: string | null;
	preview_url?: string | null;
	resolution?: string | null;
}

export interface EvidenceArtifact {
	id: string;
	type: 'IMAGE' | 'VIDEO' | (string & {});
	filename: string;
	sizeLabel: string | null;
	capturedAtDate: string | null;
	capturedAtTime: string | null;
	sha256: string | null;
	previewUrl: string | null;
	resolution: string | null;
}

export interface EvidenceRecordDetailDto extends EvidenceRecordDto {
	correlation_id?: string | null;
	usuario_responsavel?: string | null;
	cpf?: string | null;
	oab?: string | null;
	duracao?: string | null;
	tipos_dados?: string | null;
	nome_arquivo_zip?: string | null;
	tamanho_arquivo_bytes?: number | null;
	tamanho_arquivo_label?: string | null;
	package_sha256?: string | null;
	sha256_hash?: string | null;
	tsa_timestamp_token?: string | null;
	duracao_segundos?: number | null;
	num_imagens?: number | null;
	num_videos?: number | null;
	arquivo_zip_nome?: string | null;
	arquivo_zip_tamanho_bytes?: number | null;
	responsavel?: {
		nome_completo?: string | null;
		cpf?: string | null;
		numero_oab?: string | null;
	} | null;
	integridade?: {
		worm_ativo?: boolean;
		rfc3161_ativo?: boolean;
		pades_ativo?: boolean;
		package_sha256?: string | null;
	} | null;
	worm_active?: boolean;
	worm_status?: string | null;
	tsa_status?: string | null;
	tsa_authority?: string | null;
	tsa_timestamp?: string | null;
	pades_signed?: boolean;
	pades_status?: string | null;
	images?: EvidenceArtifactDto[];
	video?: EvidenceArtifactDto | null;
	artifacts?: EvidenceArtifactDto[];
	artefatos?: EvidenceArtifactDto[];
}

export interface EvidenceRecordDetail extends EvidenceRecord {
	correlationId: string | null;
	responsibleUser: string | null;
	cpf: string | null;
	oab: string | null;
	durationLabel: string | null;
	dataTypesSummary: string | null;
	archiveFilename: string | null;
	archiveSizeLabel: string | null;
	packageSha256: string | null;
	wormActive: boolean;
	wormStatus: string;
	tsaStatus: string | null;
	tsaAuthority: string | null;
	tsaTimestamp: string | null;
	padesSigned: boolean;
	padesStatus: string | null;
	images: EvidenceArtifact[];
	video: EvidenceArtifact | null;
}

/**
 * Interface Segregation Principle (ISP):
 * Segregated read-only client contract exposing only record listing
 * available in evidence-service (`GET /api/records/`).
 * Components that list records depend solely on this narrow interface.
 */
export interface RecordsReaderClient {
	listRecords(options?: RequestOptions): Promise<ApiResponse<EvidenceRecord[]>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for fetching full forensic details of a single record (`GET /api/records/{id}`, REQ 13).
 */
export interface RecordDetailsClient {
	getRecordDetails(
		recordId: string,
		options?: RequestOptions
	): Promise<ApiResponse<EvidenceRecordDetail>>;
}

/**
 * Interface Segregation Principle (ISP):
 * Narrow contract for downloading forensic PDF reports and immutable ZIP packages (REQ 14, REQ 15).
 */
export interface RecordExportClient {
	downloadReport(recordId: string, options?: RequestOptions): Promise<ApiResponse<BlobPayload>>;
	downloadZip(recordId: string, options?: RequestOptions): Promise<ApiResponse<BlobPayload>>;
}

const NAIVE_ISO_TIMESTAMP_REGEX = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2}):(\d{2})/;

const brasiliaDateFormatter = new Intl.DateTimeFormat('pt-BR', {
	timeZone: 'America/Sao_Paulo',
	day: '2-digit',
	month: '2-digit',
	year: 'numeric'
});

const brasiliaTimeFormatter = new Intl.DateTimeFormat('pt-BR', {
	timeZone: 'America/Sao_Paulo',
	hour: '2-digit',
	minute: '2-digit',
	second: '2-digit',
	hour12: false
});

export function mapRecordStatus(status: BackendRecordStatus): EvidenceRecordStatus {
	if (status === 'FALHA') {
		return 'FALHA - Crédito Estornado';
	}
	return status;
}

export function formatRecordTimestamp(value: string | null | undefined): {
	date: string | null;
	time: string | null;
} {
	if (!value) {
		return { date: null, time: null };
	}

	const trimmed = value.trim();
	const hasTimezone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(trimmed);

	if (!hasTimezone) {
		const match = NAIVE_ISO_TIMESTAMP_REGEX.exec(trimmed);
		if (match) {
			const [, year, month, day, hour, minute, second] = match;
			return {
				date: `${day}/${month}/${year}`,
				time: `${hour}:${minute}:${second}`
			};
		}
	}

	const parsed = new Date(trimmed);
	if (Number.isNaN(parsed.getTime())) {
		return { date: null, time: null };
	}

	return {
		date: brasiliaDateFormatter.format(parsed),
		time: brasiliaTimeFormatter.format(parsed)
	};
}

export function formatBytes(bytes: number | null | undefined): string | null {
	if (typeof bytes !== 'number' || !Number.isFinite(bytes) || bytes < 0) {
		return null;
	}
	if (bytes < 1024) return `${bytes} B`;
	if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
	return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export function splitDetailsSummary(summary: string): {
	detailsSummary: string;
	detailsMeta: string;
} {
	const parts = summary
		.split('•')
		.map((part) => part.trim())
		.filter(Boolean);

	if (parts.length <= 1) {
		return { detailsSummary: summary.trim(), detailsMeta: '' };
	}

	if (parts.length >= 4) {
		return {
			detailsSummary: parts.slice(0, 2).join(' • '),
			detailsMeta: parts.slice(2).join(' • ')
		};
	}

	return {
		detailsSummary: parts[0],
		detailsMeta: parts.slice(1).join(' • ')
	};
}

export function mapEvidenceRecordDto(dto: EvidenceRecordDto): EvidenceRecord {
	const start = formatRecordTimestamp(dto.data_hora_inicio);
	const end = formatRecordTimestamp(dto.data_hora_fim);
	const details = splitDetailsSummary(dto.detalhes_resumo);

	return {
		id: dto.id,
		title: dto.titulo,
		url: dto.url_alvo,
		startDate: start.date ?? '—',
		startTime: start.time ?? '—',
		endDate: end.date,
		endTime: end.time,
		detailsSummary: details.detailsSummary,
		detailsMeta: details.detailsMeta,
		status: mapRecordStatus(dto.status),
		createdByName: dto.created_by_name?.trim() || null
	};
}

function formatDurationSeconds(seconds: number | null | undefined): string | null {
	if (typeof seconds !== 'number' || !Number.isFinite(seconds) || seconds < 0) return null;
	const total = Math.floor(seconds);
	const mins = Math.floor(total / 60);
	const secs = total % 60;
	if (mins === 0) return `${secs}s`;
	return `${mins}m ${String(secs).padStart(2, '0')}s`;
}

function mapEvidenceArtifactDto(dto: EvidenceArtifactDto): EvidenceArtifact {
	const timestamp = formatRecordTimestamp(dto.captured_at);
	const rawType = (dto.type ?? dto.tipo ?? 'IMAGE').toUpperCase();
	const normalizedType = rawType === 'SCREENSHOT' ? 'IMAGE' : rawType;
	return {
		id: String(dto.id),
		type: normalizedType,
		filename: dto.filename ?? dto.nome_arquivo ?? 'arquivo',
		sizeLabel: dto.size_label ?? formatBytes(dto.size_bytes ?? dto.tamanho_bytes),
		capturedAtDate: timestamp.date,
		capturedAtTime: timestamp.time,
		sha256: dto.sha256 ?? dto.sha256_hash ?? null,
		previewUrl: dto.preview_url ?? null,
		resolution: dto.resolution ?? null
	};
}

export function mapEvidenceRecordDetailDto(dto: EvidenceRecordDetailDto): EvidenceRecordDetail {
	const base = mapEvidenceRecordDto(dto);
	const rawArtifacts = Array.isArray(dto.artifacts)
		? dto.artifacts
		: Array.isArray(dto.artefatos)
			? dto.artefatos
			: [];
	const images = Array.isArray(dto.images)
		? dto.images.map(mapEvidenceArtifactDto)
		: rawArtifacts
				.filter((artifact) => {
					const t = (artifact.type ?? artifact.tipo ?? '').toUpperCase();
					return t === 'IMAGE' || t === 'SCREENSHOT';
				})
				.map(mapEvidenceArtifactDto);

	const rawVideo =
		dto.video ??
		rawArtifacts.find((artifact) => (artifact.type ?? artifact.tipo ?? '').toUpperCase() === 'VIDEO') ??
		null;

	const wormActive = dto.worm_active ?? dto.integridade?.worm_ativo ?? dto.status === 'CONCLUIDO';
	const rfc3161Active = dto.integridade?.rfc3161_ativo ?? Boolean(dto.tsa_timestamp_token);
	const padesSigned = Boolean(dto.pades_signed ?? dto.integridade?.pades_ativo);
	const packageSha256 =
		dto.package_sha256?.trim() ||
		dto.integridade?.package_sha256?.trim() ||
		dto.sha256_hash?.trim() ||
		null;

	const countsSummary =
		typeof dto.num_imagens === 'number' || typeof dto.num_videos === 'number'
			? `${dto.num_imagens ?? images.length} imagem(ns) • ${dto.num_videos ?? (rawVideo ? 1 : 0)} vídeo(s)`
			: null;

	return {
		...base,
		correlationId: dto.correlation_id ?? null,
		responsibleUser:
			dto.usuario_responsavel?.trim() ||
			dto.responsavel?.nome_completo?.trim() ||
			base.createdByName,
		cpf: dto.cpf?.trim() || dto.responsavel?.cpf?.trim() || null,
		oab: dto.oab?.trim() || dto.responsavel?.numero_oab?.trim() || null,
		durationLabel: dto.duracao?.trim() || formatDurationSeconds(dto.duracao_segundos),
		dataTypesSummary: dto.tipos_dados?.trim() || countsSummary || dto.detalhes_resumo || null,
		archiveFilename: dto.nome_arquivo_zip?.trim() || dto.arquivo_zip_nome?.trim() || null,
		archiveSizeLabel:
			dto.tamanho_arquivo_label ??
			formatBytes(dto.tamanho_arquivo_bytes ?? dto.arquivo_zip_tamanho_bytes),
		packageSha256,
		wormActive,
		wormStatus:
			dto.worm_status ??
			(wormActive ? 'Armazenamento Imutável WORM Ativo' : 'Aguardando selagem WORM'),
		tsaStatus:
			dto.tsa_status ?? (rfc3161Active ? 'Carimbo de Tempo RFC 3161 Ativo' : null),
		tsaAuthority: dto.tsa_authority ?? null,
		tsaTimestamp: dto.tsa_timestamp ?? null,
		padesSigned,
		padesStatus:
			dto.pades_status ?? (padesSigned ? 'Assinatura Digital PAdES Aplicada' : null),
		images,
		video: rawVideo ? mapEvidenceArtifactDto(rawVideo) : null
	};
}

export function createRecordsReaderClient(httpClient: HttpGetClient): RecordsReaderClient {
	return {
		async listRecords(options) {
			const response = await httpClient.get<EvidenceRecordDto[]>('/api/records/', options);
			const items = Array.isArray(response.data) ? response.data : [];
			return {
				data: items.map(mapEvidenceRecordDto),
				correlationId: response.correlationId
			};
		}
	};
}

export function createRecordDetailsClient(httpClient: HttpGetClient): RecordDetailsClient {
	return {
		async getRecordDetails(recordId, options) {
			const encodedId = encodeURIComponent(recordId);
			const response = await httpClient.get<EvidenceRecordDetailDto>(
				`/api/records/${encodedId}`,
				options
			);
			return {
				data: mapEvidenceRecordDetailDto(response.data),
				correlationId: response.correlationId
			};
		}
	};
}

export function createRecordExportClient(httpClient: HttpBlobClient): RecordExportClient {
	return {
		downloadReport(recordId, options) {
			const encodedId = encodeURIComponent(recordId);
			return httpClient.getBlob(`/api/records/${encodedId}/report`, options);
		},
		downloadZip(recordId, options) {
			const encodedId = encodeURIComponent(recordId);
			return httpClient.getBlob(`/api/records/${encodedId}/zip`, options);
		}
	};
}

const evidenceServiceBaseUrl =
	(import.meta as ImportMeta & { env?: Record<string, string | undefined> }).env
		?.VITE_EVIDENCE_SERVICE_URL ?? '';

export const evidenceHttpClient = createHttpClient({
	baseUrl: evidenceServiceBaseUrl,
	getAuthToken: () => authSession.getAuthToken(),
	onUnauthorized: () => authSession.clearSession()
});

export const recordsReaderClient: RecordsReaderClient =
	createRecordsReaderClient(evidenceHttpClient);

export const recordDetailsClient: RecordDetailsClient =
	createRecordDetailsClient(evidenceHttpClient);

export const recordExportClient: RecordExportClient = createRecordExportClient(evidenceHttpClient);
