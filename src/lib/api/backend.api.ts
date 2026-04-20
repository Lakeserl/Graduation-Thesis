/**
 * Define API url.
 */
export const BACKEND_API_URL =
	process.env.NEXT_PUBLIC_BACKEND_API_URL || 'http://localhost:8000';

// ─── GET ────────────────────────────────────────────────────────────────────

/**
 * Fetch the user profile for the current user.
 * Returns a JSON object with the following structure:
 * @object
 * {
 *  "enrolled": boolean,
 *  "is_calibrated": boolean,
 *  "is_finetuned": boolean
 * }
 */
export function getUserPreloadRecognition({
	userId,
	token,
	timeout = 10000,
}: {
	userId: string;
	token: string;
	timeout?: number;
}) {
	return fetch(
		`${BACKEND_API_URL}/api/enrollment/profile/${userId}?token=${token}`,
		{
			method: 'GET',
			signal: AbortSignal.timeout(timeout), // 10 seconds timeout
		}
	);
}
