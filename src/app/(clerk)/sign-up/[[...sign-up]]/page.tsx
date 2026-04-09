import { CenteredLayout } from '@/components/layouts/CenteredLayout';
import { LinearPurpleBackground } from '@/components/layouts/LinearPurpleBackground';
import { SignUp } from '@clerk/nextjs';

export default function Page() {
	return (
		<LinearPurpleBackground>
			<CenteredLayout>
				<SignUp />
			</CenteredLayout>
		</LinearPurpleBackground>
	);
}
