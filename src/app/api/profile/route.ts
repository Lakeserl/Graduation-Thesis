import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { currentUser } from '@clerk/nextjs/server';

export async function GET(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		return Response({ userId: user.id });
	} catch (err) {
		return InternalServerErrorResponse((err as Error).message);
	}
}
