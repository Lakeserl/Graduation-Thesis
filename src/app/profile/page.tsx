'use client';

import { AvatarFrame } from '@/components/ui/display/AvatarFrame';
import { AreaPreferencesModal } from '@/components/ui/informations/AreaPreferencesModal';
import { useClerkUser } from '@/context/ClerkUserContext';
import { syncUser } from '@/lib/api';
import { useState } from 'react';
import { UserArea } from '../../../.prisma/generated';
import Constants from '@/lib/constants/Contants';

export default function ProfilePage() {
	const { user } = useClerkUser();

	const [editing, setEditing] = useState(false);
	const [firstName, setFirstName] = useState(user?.firstName ?? '');
	const [lastName, setLastName] = useState(user?.lastName ?? '');
	const [bio, setBio] = useState(user?.bio ?? '');
	const [saving, setSaving] = useState(false);
	const [areaModalOpen, setAreaModalOpen] = useState(false);

	const handleSave = async () => {
		setSaving(true);
		const clerkUpdated = await user!
			.update({
				firstName,
				lastName,
				unsafeMetadata: {
					...user!.unsafeMetadata,
					bio,
				},
			})
			.catch((err) => err);

		if (clerkUpdated instanceof Error) {
			console.error('Error updating Clerk profile:', clerkUpdated);
			alert('There was an error saving your profile. Please try again.');
			setSaving(false);
			return;
		}

		await syncUser().catch((err) => err);

		setSaving(false);
		setEditing(false);
	};

	return (
		<div>
			<AreaPreferencesModal
				isOpen={areaModalOpen}
				mode="change"
				onClose={() => setAreaModalOpen(false)}
				onSuccess={() => setAreaModalOpen(false)}
			/>

			{/* Profile Content */}
			<div className="max-w-3xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
				<div className="bg-white rounded-xl shadow-lg p-6 sm:p-8">
					<div className="text-center place-items-center mb-6 sm:mb-8">
						<div className="my-2">
							<AvatarFrame
								avatarUrl={user?.imageUrl}
								username={user?.firstName}
								frameWidth={20}
								className="sm:w-24 sm:h-24"
							/>
						</div>
						<h1 className="text-2xl sm:text-3xl font-bold text-gray-800">
							{user?.firstName ?? ''} {user?.lastName ?? ''}
						</h1>
						<p className="text-sm sm:text-base text-gray-500">
							{user?.primaryEmailAddress?.emailAddress ?? '*No Email*'}
						</p>
					</div>

					<div className="space-y-4 sm:space-y-6">
						<div className="grid grid-cols-1 sm:grid-cols-2 gap-4 sm:gap-6">
							<div>
								<label className="block text-sm font-medium text-gray-700 mb-2">
									First Name
								</label>
								{editing ? (
									<input
										type="text"
										value={firstName}
										onChange={(e) => setFirstName(e.target.value)}
										className="w-full px-3 sm:px-4 py-2 sm:py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-sm sm:text-base text-black"
										placeholder="Your first name"
									/>
								) : (
									<div className="text-base sm:text-lg text-gray-800">
										{user?.firstName || '*Not set*'}
									</div>
								)}
							</div>

							<div>
								<label className="block text-sm font-medium text-gray-700 mb-2">
									Last Name
								</label>
								{editing ? (
									<input
										type="text"
										value={lastName}
										onChange={(e) => setLastName(e.target.value)}
										className="w-full px-3 sm:px-4 py-2 sm:py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-sm sm:text-base text-black"
										placeholder="Your last name"
									/>
								) : (
									<div className="text-base sm:text-lg text-gray-800">
										{user?.lastName || '*Not set*'}
									</div>
								)}
							</div>
						</div>

						<div>
							<label className="block text-sm font-medium text-gray-700 mb-2">
								Bio
							</label>
							{editing ? (
								<input
									value={bio}
									onChange={(e) => setBio(e.target.value)}
									className="w-full px-3 sm:px-4 py-2 sm:py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-sm sm:text-base text-black"
									placeholder="Tell us about yourself"
								/>
							) : (
								<div className="text-sm sm:text-base text-gray-800">
									{bio || '*No bio yet*'}
								</div>
							)}
						</div>

						{/* Area preference */}
						<div>
							<label className="block text-sm font-medium text-gray-700 mb-2">
								Khu vực phương ngữ
							</label>
							<div className="flex items-center gap-3">
								<div className="text-sm sm:text-base text-gray-800">
									{user?.area
										? Constants.USER_AREA_LABELS[user.area]
										: '*Chưa chọn*'}
								</div>
								<button
									onClick={() => setAreaModalOpen(true)}
									className="text-xs px-3 py-1 rounded-full border border-indigo-400 text-indigo-600 hover:bg-indigo-50 transition"
								>
									Thay đổi
								</button>
							</div>
						</div>

						<div className="flex flex-col sm:flex-row gap-3 sm:gap-4 mt-6 sm:mt-8">
							{editing ? (
								<>
									<button
										onClick={handleSave}
										disabled={saving}
										className="flex-1 bg-indigo-600 text-white py-2 sm:py-3 rounded-lg font-semibold hover:bg-indigo-700 transition text-sm sm:text-base"
									>
										{saving ? 'Saving...' : 'Save Changes'}
									</button>
									<button
										onClick={() => {
											setEditing(false);
											setFirstName(user?.firstName || '');
											setLastName(user?.lastName || '');
											setBio((user!.unsafeMetadata?.bio as string) || '');
										}}
										disabled={saving}
										className="flex-1 bg-gray-200 text-gray-700 py-2 sm:py-3 rounded-lg font-semibold hover:bg-gray-300 transition text-sm sm:text-base"
									>
										Cancel
									</button>
								</>
							) : (
								<button
									onClick={() => setEditing(true)}
									className="w-full bg-indigo-600 text-white py-2 sm:py-3 rounded-lg font-semibold hover:bg-indigo-700 transition text-sm sm:text-base"
								>
									Edit Profile
								</button>
							)}
						</div>
					</div>
				</div>
			</div>
		</div>
	);
}
