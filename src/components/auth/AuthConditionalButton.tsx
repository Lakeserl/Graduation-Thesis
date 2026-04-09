'use client';

import {
	Button,
	ButtonSize,
	ButtonVariant,
} from '@/components/ui/atoms/Button';
import { PROTECTED_ROUTES, ROUTES } from '@/lib/constants';
import { useAuth } from '@clerk/nextjs';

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
	unauthenticatedHref = ROUTES.LOGIN,
	variant = 'primary',
	size = 'md',
	className = '',
}: AuthConditionalButtonProps) {
	const { userId } = useAuth();

	if (authenticatedText === '' && userId) return <></>;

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
