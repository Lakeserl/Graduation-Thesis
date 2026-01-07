'use client';

import { MessageConversations } from '@/components/ui/features/MessageConversations';
import { MessagesHeader } from '@/components/ui/features/MessagesHeader';
import { LoadingAnimation } from '@/components/ui/feedback/LoadingAnimation';
import { useUser } from '@clerk/nextjs';
import { useParams } from 'next/navigation';
import { useEffect, useState } from 'react';

interface LayoutWrapperProps {
	children: React.ReactNode;
}

export default function LayoutWrapper({ children }: LayoutWrapperProps) {
	const { isLoaded } = useUser();
	const params = useParams();
	const selectedUserId = params.userId as string | undefined;
	// For mobile sidebar toggling
	const [showSidebar, setShowSidebar] = useState(false);

	// Close sidebar when selecting a user on mobile
	useEffect(() => {
		const timer = setTimeout(() => {
			if (selectedUserId) {
				setShowSidebar(false);
			}
		}, 0);
		return () => clearTimeout(timer);
	}, [selectedUserId]);

	if (!isLoaded) {
		return (
			<div className="min-h-screen flex items-center justify-center">
				<LoadingAnimation />
			</div>
		);
	}

	return (
		<div className="flex flex-col overflow-hidden">
			<MessagesHeader />

			{/* Main Content */}
			<div className="flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 py-4 sm:py-8 flex flex-col min-h-0">
				<div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 lg:gap-8 flex-1 min-h-0 relative">
					{/* Sidebar - Overlay on mobile when toggled, static on desktop */}
					<MessageConversations />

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
