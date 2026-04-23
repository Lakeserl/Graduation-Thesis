interface CenteredLayoutProps {
	children: React.ReactNode;
}

export function CenteredLayout({ children }: CenteredLayoutProps) {
	return (
		<div className="flex justify-center items-center h-screen">{children}</div>
	);
}
