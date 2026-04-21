'use client';

import { MessageConversations } from '@/components/ui/features/MessageConversations';
import { MessagesHeader } from '@/components/ui/features/MessagesHeader';
import { LoadingAnimation } from '@/components/ui/feedback/LoadingAnimation';
import { AreaPreferencesModal } from '@/components/ui/informations/AreaPreferencesModal';
import { PreloadRecognitionModal } from '@/components/ui/informations/PreloadRecognitionModal';
import { useClerkUser } from '@/components/context/ClerkUserContext';
import { useUser } from '@clerk/nextjs';
import { useParams } from 'next/navigation';
import { useCallback, useState } from 'react';
import { UserArea } from '../../../.prisma/generated';

interface LayoutWrapperProps {
	children: React.ReactNode;
}

export default function LayoutWrapper({ children }: LayoutWrapperProps) {
	const { isLoaded } = useUser();
	const { user, isPreloadRecognitionLoading } = useClerkUser();
	const params = useParams();
	const selectedUserId = params.userId as string | undefined;

	// ── Preload recognition modal state ───────────────────────────────────────
	// Show whenever: area is set AND (isDeaf is null OR isDeaf=true with incomplete steps)
	const needsPreloadCheck =
		isLoaded &&
		!!user &&
		!!user.area &&
		!isPreloadRecognitionLoading &&
		(user.isDeaf === null ||
			(user.isDeaf === true && (!user.isCalibrated || !user.isFineTuned)));

	const [preloadOpen, setPreloadOpen] = useState(false);
	const [areaJustSelected, setAreaJustSelected] = useState(false);

	const handleAreaSuccess = useCallback(() => {
		// After area is saved, open the preload recognition modal
		setAreaJustSelected(true);
		setPreloadOpen(true);
	}, []);

	// Also open automatically when user already has area but hasn't done preload
	const autoOpenPreload = needsPreloadCheck && !areaJustSelected;

	const isPreloadModalOpen = preloadOpen || autoOpenPreload;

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
				onSuccess={handleAreaSuccess}
			/>

			<PreloadRecognitionModal
				isOpen={isPreloadModalOpen}
				onClose={() => {
					setPreloadOpen(false);
					setAreaJustSelected(false);
				}}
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
