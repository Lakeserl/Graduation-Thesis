'use client';

import { useAuth } from '@clerk/nextjs';
import { PROTECTED_ROUTES, ROUTES } from '@/lib/constants';
import { Button, ButtonSize, ButtonVariant } from '@/components/ui/Button';

interface AuthConditionalButtonProps {
	authenticatedText?: string;
	unauthenticatedText?: string;
	authenticatedHref?: string;
	unauthenticatedHref?: string;
	variant?: ButtonVariant;
	size?: ButtonSize;
	className?: string;
}

export function AuthConditionalButton({
	authenticatedText = 'Go to Messages',
	unauthenticatedText = 'Get Started Free',
	authenticatedHref = PROTECTED_ROUTES.MESSAGES,
	unauthenticatedHref = ROUTES.REGISTER,
	variant = 'primary',
	size = 'md',
	className = '',
}: AuthConditionalButtonProps) {
	const { userId } = useAuth();

	return (
		<Button
			variant={variant}
			size={size}
			href={userId ? authenticatedHref : unauthenticatedHref}
			className={className}
		>
			{userId ? authenticatedText : unauthenticatedText}
		</Button>
	);
}
