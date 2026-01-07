interface AvatarFrameProps {
	avatarUrl?: string;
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
	return avatarUrl ? (
		// eslint-disable-next-line @next/next/no-img-element
		<img
			src={avatarUrl}
			alt={username || 'User'}
			className={`w-${frameWidth} h-${frameWidth} rounded-full object-cover shadow-md group-hover:scale-110 transition border-2 border-b-purple-400 ${className || ''}`}
		/>
	) : (
		<div
			className={`w-${frameWidth} h-${frameWidth} bg-linear-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-md group-hover:scale-110 transition text-sm sm:text-base ${className || ''}`}
		>
			{username?.[0] || 'U'}
		</div>
	);
}
