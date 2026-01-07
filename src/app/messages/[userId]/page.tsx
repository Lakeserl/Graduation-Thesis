'use client';

import { useParams } from 'next/navigation';

export default function MessagesUserPage() {
	const params = useParams();
	const receiverId = params.userId;

	return (
		<div className="text-center max-w-md">
			todo: add chat box here with receiverId: {receiverId}
		</div>
	);
}
