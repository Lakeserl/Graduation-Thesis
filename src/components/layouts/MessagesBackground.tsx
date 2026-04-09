interface MessagesBackgroundProps {
	children: React.ReactNode;
}

export function MessagesBackground({ children }: MessagesBackgroundProps) {
	return (
		<div className="min-h-screen bg-linear-to-br from-indigo-200 via-purple-100 to-pink-200 animate-gradient">
			{children}
		</div>
	);
}
