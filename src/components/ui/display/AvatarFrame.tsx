interface AvatarFrameProps {
	avatarUrl?: string | null;
	avatarBorder?: boolean;
	frameWidth: number;
	username?: string | null;
	className?: string;
}

export function AvatarFrame({
	avatarUrl,
	frameWidth,
	username = 'User',
	className,
}: AvatarFrameProps) {
	// Map size to Tailwind classes
	const sizeClasses: Record<string | number, string> = {
		8: 'w-8 h-8',
		10: 'w-10 h-10',
		12: 'w-12 h-12',
		14: 'w-14 h-14',
		16: 'w-16 h-16',
		20: 'w-20 h-20',
		24: 'w-24 h-24',
	};

	const widthClass = sizeClasses[frameWidth] || 'w-10 h-10';

	return avatarUrl ? (
		// eslint-disable-next-line @next/next/no-img-element
		<img
			src={avatarUrl}
			alt={username || 'User'}
			className={`${widthClass} rounded-full object-cover shadow-md group-hover:scale-110 transition ${className || ''}`}
		/>
	) : (
		<div
			className={`${widthClass} bg-linear-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-md group-hover:scale-110 transition text-sm sm:text-base ${className || ''}`}
		>
			{username?.[0] || 'U'}
		</div>
	);
}
