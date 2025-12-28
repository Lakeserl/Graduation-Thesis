'use client';

import { useUser } from '@clerk/nextjs';

export default function Page() {
	const { user } = useUser();
	return (
		<div className="text-white">
			<div>Profile Page</div>
			<div>
				{user ? (
					<div>
						<p>ID: {user.id}</p>
						<p>
							Name: {user.firstName} {user.lastName}
						</p>
						<p>Email: {user.primaryEmailAddress?.emailAddress}</p>
						<p>Image URL: {user.imageUrl}</p>
					</div>
				) : (
					<p>Loading user data...</p>
				)}
			</div>
		</div>
	);
}
