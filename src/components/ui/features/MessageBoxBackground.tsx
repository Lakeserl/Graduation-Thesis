interface MessageBoxBackgroundProps {
	children: React.ReactNode;
}

export function MessageBoxBackground({ children }: MessageBoxBackgroundProps) {
	return (
		<div className="flex items-center justify-center glass rounded-2xl sm:rounded-3xl shadow-xl p-6 sm:p-8 h-full animate-slide-up">
			{children}
		</div>
	);
}
