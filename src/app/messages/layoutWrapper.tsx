'use client';

import { MessageConversations } from '@/components/ui/features/MessageConversations';
import { MessagesHeader } from '@/components/ui/features/MessagesHeader';
import { LoadingAnimation } from '@/components/ui/feedback/LoadingAnimation';
import { AreaPreferencesModal } from '@/components/ui/informations/AreaPreferencesModal';
import { useClerkUser } from '@/components/context/ClerkUserContext';
import { useUser } from '@clerk/nextjs';
import { useParams } from 'next/navigation';

interface LayoutWrapperProps {
	children: React.ReactNode;
}

export default function LayoutWrapper({ children }: LayoutWrapperProps) {
	const { isLoaded } = useUser();
	const { user } = useClerkUser();
	const params = useParams();
	const selectedUserId = params.userId as string | undefined;

	const needsArea = isLoaded && !!user && !user.area;

	if (!isLoaded) {
		return (
			<div className="min-h-screen flex items-center justify-center">
				<LoadingAnimation />
			</div>
		);
	}

	return (
		<div className="flex flex-col overflow-hidden">
			<AreaPreferencesModal
				isOpen={needsArea}
				mode="force"
				onSuccess={() => {}}
			/>

			<MessagesHeader />

			{/* Main Content */}
			<div className="flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 py-4 sm:py-8 flex flex-col min-h-0">
				<div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 lg:gap-8 flex-1 min-h-0 relative">
					{/* Sidebar */}
					<MessageConversations selectedUserId={selectedUserId} />

					{/* Chat Area */}
					<div
						className={`${
							!selectedUserId ? 'hidden lg:flex' : 'flex'
						} lg:col-span-2 min-h-0 flex-col`}
					>
						{children}
					</div>
				</div>
			</div>
		</div>
	);
}
