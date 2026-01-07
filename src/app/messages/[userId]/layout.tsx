import { MessageBoxBackground } from '@/components/ui/features/MessageBoxBackground';
import { userService } from '@/services/user.service';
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
	const isExists = await userService.isUserExists(resolvedParams.userId);

	return (
		<MessageBoxBackground>
			{isExists ? children : <PageUserNotFound />}
		</MessageBoxBackground>
	);
}
