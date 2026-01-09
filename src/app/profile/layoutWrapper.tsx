'use client';

import { LoadingAnimation } from '@/components/ui/feedback/LoadingAnimation';
import { MessagesHeader } from '@/components/ui/features/MessagesHeader';
import { useUser } from '@clerk/nextjs';

interface LayoutWrapperProps {
	children: React.ReactNode;
}

export default function LayoutWrapper({ children }: LayoutWrapperProps) {
	const { isLoaded } = useUser();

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

			{children}
		</div>
	);
}
