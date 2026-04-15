import Link from 'next/link';

export type ButtonVariant = 'primary' | 'secondary' | 'ghost';
export type ButtonSize = 'sm' | 'md' | 'lg';

interface ButtonProps {
	variant?: ButtonVariant;
	size?: ButtonSize;
	children: React.ReactNode;
	href?: string;
	className?: string;
	onClick?: () => void;
	isLoading?: boolean;
}

export function Button({
	variant = 'primary',
	size = 'md',
	children,
	href,
	className = '',
	onClick,
	isLoading = false,
}: ButtonProps) {
	const baseStyles = 'rounded-full transition font-medium inline-block';

	const variants: Record<ButtonVariant, string> = {
		primary:
			'bg-linear-to-r from-indigo-600 to-purple-600 text-white hover:shadow-lg hover:scale-105',
		secondary:
			'bg-white text-indigo-600 hover:bg-indigo-50 shadow-xl hover:scale-105 active:scale-95',
		ghost: 'text-indigo-600 hover:bg-indigo-50',
	};

	const sizes: Record<ButtonSize, string> = {
		sm: 'px-4 sm:px-6 py-2 text-sm sm:text-base',
		md: 'px-6 sm:px-8 py-3 sm:py-4 text-base sm:text-lg font-bold',
		lg: 'px-8 sm:px-10 py-3 sm:py-4 text-base sm:text-lg font-bold',
	};

	const classes =
		`${baseStyles} ${variants[variant]} ${sizes[size]} ${isLoading ? 'opacity-50 cursor-not-allowed' : ''} ${className}`.trim();

	if (href) {
		return (
			<Link href={href} className={classes}>
				{children}
			</Link>
		);
	}

	return (
		<button onClick={onClick} className={classes} disabled={isLoading}>
			{children}
		</button>
	);
}
