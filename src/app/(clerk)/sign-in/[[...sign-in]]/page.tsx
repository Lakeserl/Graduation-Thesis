import { CenteredLayout } from '@/components/layouts/CenteredLayout';
import { LinearPurpleBackground } from '@/components/layouts/LinearPurpleBackground';
import { SignIn } from '@clerk/nextjs';

export default function Page() {
	return (
		<LinearPurpleBackground>
			<CenteredLayout>
				<SignIn withSignUp={true} />
			</CenteredLayout>
		</LinearPurpleBackground>
	);
}
