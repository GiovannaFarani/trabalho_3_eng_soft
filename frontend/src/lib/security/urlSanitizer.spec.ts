import { describe, expect, it } from 'vitest';
import { sanitizeDownloadFilename, toSafeHttpUrl, toSafeRasterDataUri } from './urlSanitizer.ts';

describe('urlSanitizer security helpers', () => {
	it('allows only http and https URLs and rejects dangerous schemes', () => {
		expect(toSafeHttpUrl('https://www.mercadopago.com.br/checkout/v1/redirect')).toBe(
			'https://www.mercadopago.com.br/checkout/v1/redirect'
		);
		expect(toSafeHttpUrl('http://localhost:9000/bucket/file.png')).toBe(
			'http://localhost:9000/bucket/file.png'
		);
		expect(toSafeHttpUrl('javascript:alert(1)')).toBeNull();
		expect(toSafeHttpUrl('data:text/html,<script>alert(1)</script>')).toBeNull();
		expect(toSafeHttpUrl('file:///etc/passwd')).toBeNull();
		expect(toSafeHttpUrl('not a url')).toBeNull();
	});

	it('allows raster base64 QR codes and rejects SVG or non-image data URIs', () => {
		expect(toSafeRasterDataUri('iVBORw0KGgo=')).toBe('data:image/png;base64,iVBORw0KGgo=');
		expect(toSafeRasterDataUri('data:image/png;base64,iVBORw0KGgo=')).toBe(
			'data:image/png;base64,iVBORw0KGgo='
		);
		expect(toSafeRasterDataUri('data:image/svg+xml;base64,PHN2Zz4=')).toBeNull();
		expect(toSafeRasterDataUri('data:text/html;base64,PHNjcmlwdD4=')).toBeNull();
		expect(toSafeRasterDataUri('javascript:alert(1)')).toBeNull();
	});

	it('strips path traversal, slashes, and control chars from download filenames', () => {
		expect(sanitizeDownloadFilename('relatorio_VRD-2026-0104.pdf')).toBe(
			'relatorio_VRD-2026-0104.pdf'
		);
		expect(sanitizeDownloadFilename('../../etc/passwd')).toBe('passwd');
		expect(sanitizeDownloadFilename('..\\..\\evil.zip')).toBe('evil.zip');
		expect(sanitizeDownloadFilename('report\r\n.pdf')).toBe('report.pdf');
		expect(sanitizeDownloadFilename('...')).toBeNull();
	});
});
