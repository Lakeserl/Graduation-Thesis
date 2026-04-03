import { MessagesBackground } from '@/components/layouts/MessagesBackground';
import { MessagesHeader } from '@/components/ui/features/MessagesHeader';
import { Metadata } from 'next';

export const metadata: Metadata = {
	title: 'Debug Development | Sign Connect',
};

export default function ProfileLayout({
	children,
}: Readonly<{
	children: React.ReactNode;
}>) {
	return (
		<div className="">
			<MessagesHeader />
			<MessagesBackground>{children}</MessagesBackground>
		</div>
	);
}
