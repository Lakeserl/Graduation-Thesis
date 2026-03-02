import { MessageBoxBackground } from '@/components/ui/features/MessageBoxBackground';
import { userService } from '@/services/user.service';
import { currentUser } from '@clerk/nextjs/server';
import { PageUserNotFound } from './pageUserNotFound';

interface MessagesUserLayoutProps {
	children: React.ReactNode;
	params: Promise<{
		userId: string;
	}>;
}

export default async function MessagesUserLayout({
	children,
	params,
}: MessagesUserLayoutProps) {
	const resolvedParams = await params;
	const [isExists, selfUser] = await Promise.all([
		userService.isUserExists(resolvedParams.userId),
		currentUser(),
	]);
	const isTextToSelf = selfUser?.id === resolvedParams.userId;

	return (
		<MessageBoxBackground>
			{!isTextToSelf && isExists ? children : <PageUserNotFound />}
		</MessageBoxBackground>
	);
}
