import GuestBackground from '@/components/GuestBackground';
import { SignUp } from '@clerk/nextjs';

export default function Page() {
	return (
		<GuestBackground>
			<div className="flex justify-center items-center h-screen">
				<SignUp />
			</div>
		</GuestBackground>
	);
}
