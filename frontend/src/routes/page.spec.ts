import { describe, expect, it, vi } from 'vitest';

vi.mock('$app/paths', () => ({
	resolve: (route: string) => route
}));

import { load } from './+page.ts';

describe('root +page.ts redirect', () => {
	it('redirects / to /login with HTTP 307', () => {
		try {
			load({} as never);
			expect.unreachable('Expected redirect to be thrown');
		} catch (thrown) {
			expect(thrown).toMatchObject({
				status: 307,
				location: '/login'
			});
		}
	});
});
