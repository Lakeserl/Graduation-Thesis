import GuestBackground from '@/components/GuestBackground';
import { SignIn } from '@clerk/nextjs';

export default function Page() {
	return (
		<GuestBackground>
			<div className="flex justify-center items-center h-screen">
				<SignIn withSignUp={true} />
			</div>
		</GuestBackground>
	);
}
