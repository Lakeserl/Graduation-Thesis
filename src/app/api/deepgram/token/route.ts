import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { currentUser } from '@clerk/nextjs/server';
import { createClient, DeepgramError } from '@deepgram/sdk';
import { type NextRequest } from 'next/server';

export const revalidate = 0;

export async function GET(request: NextRequest) {
	const apiKey = process.env.DEEPGRAM_KEY ?? '';

	if (!apiKey) {
		return InternalServerErrorResponse(
			'DEEPGRAM_KEY is not configured on the server.'
		);
	}

	const user = await currentUser();
	if (!user) return UnauthorizedResponse();

	// In development, return the key directly to avoid token quota issues (still requires auth).
	if (process.env.NODE_ENV === 'development') {
		const devResponse = Response({ key: apiKey });
		devResponse.headers.set('Cache-Control', 'no-store');
		return devResponse;
	}

	const deepgram = createClient(apiKey);

	const { result: tokenResult, error: tokenError } =
		await deepgram.auth.grantToken();

	if (tokenError) {
		console.error('[Deepgram] Token grant error:', tokenError);

		if (tokenError instanceof DeepgramError) {
			return Response({ error: tokenError.message }, 500);
		}

		return Response({ error: 'Failed to generate Deepgram token.' }, 500);
	}

	// Bust every layer of caching — tokens should never be reused across requests.
	const url = request.url;
	const response = Response({ ...tokenResult, url });
	response.headers.set('Surrogate-Control', 'no-store');
	response.headers.set(
		'Cache-Control',
		's-maxage=0, no-store, no-cache, must-revalidate, proxy-revalidate'
	);
	response.headers.set('Expires', '0');

	return response;
}
