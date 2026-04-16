'use client';

import { LoadingAnimation } from '@/components/ui/feedback/LoadingAnimation';
import { MessagesHeader } from '@/components/ui/features/MessagesHeader';
import { AreaPreferencesModal } from '@/components/ui/informations/AreaPreferencesModal';
import { useClerkUser } from '@/components/context/ClerkUserContext';
import { useUser } from '@clerk/nextjs';

interface LayoutWrapperProps {
	children: React.ReactNode;
}

export default function LayoutWrapper({ children }: LayoutWrapperProps) {
	const { isLoaded } = useUser();
	const { user } = useClerkUser();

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

			{children}
		</div>
	);
}
