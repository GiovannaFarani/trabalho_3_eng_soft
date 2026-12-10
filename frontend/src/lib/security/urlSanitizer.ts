const ALLOWED_HTTP_PROTOCOLS = new Set(['https:', 'http:']);
const SAFE_RASTER_DATA_URI_REGEX = /^data:image\/(png|jpeg|webp);base64,[A-Za-z0-9+/=\s]+$/i;
const RAW_BASE64_REGEX = /^[A-Za-z0-9+/=\s]+$/;

/**
 * Validates that a URL uses an explicit `http:` or `https:` scheme.
 * Rejects `javascript:`, `data:`, `vbscript:`, `file:`, and malformed URLs.
 */
export function toSafeHttpUrl(rawUrl: string | null | undefined): string | null {
	if (!rawUrl) return null;
	const trimmed = rawUrl.trim();
	if (!trimmed) return null;
	try {
		const parsed = new URL(trimmed);
		if (!ALLOWED_HTTP_PROTOCOLS.has(parsed.protocol)) {
			return null;
		}
		return parsed.toString();
	} catch {
		return null;
	}
}

/**
 * Validates a QR code image payload as either a raster data URI (PNG/JPEG/WebP)
 * or raw Base64 (converted to `data:image/png;base64,...`).
 * Rejects SVG data URIs (`data:image/svg+xml`) and arbitrary schemes.
 */
export function toSafeRasterDataUri(raw: string | null | undefined): string | null {
	if (!raw) return null;
	const trimmed = raw.trim();
	if (!trimmed) return null;

	if (trimmed.toLowerCase().startsWith('data:')) {
		return SAFE_RASTER_DATA_URI_REGEX.test(trimmed) ? trimmed : null;
	}

	if (RAW_BASE64_REGEX.test(trimmed)) {
		return `data:image/png;base64,${trimmed.replace(/\s+/g, '')}`;
	}

	return null;
}

/**
 * Strips path separators, traversal segments, and control characters from a
 * downloaded filename received in a Content-Disposition header.
 */
export function sanitizeDownloadFilename(filename: string | null | undefined): string | null {
	if (!filename) return null;
	const withoutControl = Array.from(filename)
		.filter((char) => {
			const code = char.charCodeAt(0);
			return code >= 32 && code !== 127;
		})
		.join('');
	const baseName = withoutControl.split(/[/\\]/).pop() ?? '';
	const cleaned = baseName.replace(/^\.+/, '').trim();
	return cleaned || null;
}
