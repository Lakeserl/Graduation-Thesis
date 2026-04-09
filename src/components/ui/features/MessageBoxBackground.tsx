interface MessageBoxBackgroundProps {
	children: React.ReactNode;
}

export function MessageBoxBackground({ children }: MessageBoxBackgroundProps) {
	return (
		<div className="flex items-center justify-center glass rounded-2xl sm:rounded-3xl shadow-xl animate-slide-up h-[calc(100vh-7rem)] sm:h-[calc(100vh-10rem)] overflow-hidden">
			{children}
		</div>
	);
}
