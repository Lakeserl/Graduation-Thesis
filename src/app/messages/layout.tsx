import { MessagesBackground } from '@/components/layouts/MessagesBackground';
import { Metadata } from 'next';
import LayoutWrapper from './layoutWrapper';

export const metadata: Metadata = {
	title: 'Messages | Sign Connect',
};

export default function MessagesLayout({
	children,
}: Readonly<{
	children: React.ReactNode;
}>) {
	return (
		<MessagesBackground>
			<LayoutWrapper>{children}</LayoutWrapper>
		</MessagesBackground>
	);
}
