interface LinearPurpleBackgroundProps {
	children: React.ReactNode;
}

export function LinearPurpleBackground({
	children,
}: LinearPurpleBackgroundProps) {
	return (
		<div className="min-h-screen bg-linear-to-br from-indigo-400 via-purple-400 to-pink-500 animate-gradient bg-size-[400%_400%]">
			{children}
		</div>
	);
}
