import { VSLStatus } from '@/hooks/useVSLLandmarks';
import { UserArea } from '../../../.prisma/generated';

class Constants extends null {
	static readonly ONLINE_THRESHOLD = 3 * 60 * 1000; // 3 minutes in milliseconds
	static readonly MAX_MESSAGE_LENGTH = 2000; // Maximum allowed message length

	/** How long the phone rings before auto-miss (ms). */
	static readonly CALL_RINGING_TIMEOUT_MS = 2 * 60 * 1000; // 2 minutes

	/** Duration of "stop calling me" cooldown (ms). */
	static readonly CALL_COOLDOWN_MS = 5 * 60 * 1000; // 5 minutes

	static readonly USER_AREA_INFO: {
		value: UserArea;
		label: string;
		description: string;
	}[] = [
		{
			value: 'Bac',
			label: 'Miền Bắc',
			description: 'Phương ngữ khu vực miền Bắc Việt Nam',
		},
		{
			value: 'Trung',
			label: 'Miền Trung',
			description: 'Phương ngữ khu vực miền Trung Việt Nam',
		},
		{
			value: 'Nam',
			label: 'Miền Nam',
			description: 'Phương ngữ khu vực miền Nam Việt Nam',
		},
	];

	static readonly USER_AREA_LABELS: Record<UserArea, string> = {
		Bac: 'Miền Bắc',
		Trung: 'Miền Trung',
		Nam: 'Miền Nam',
	};

	static readonly VSL_STATUS_LABEL: Record<VSLStatus, string> = {
		idle: 'Ngôn ngữ ký hiệu',
		connecting: 'Đang kết nối…',
		connected: 'Đang tải model…',
		ready: 'Ngôn ngữ ký hiệu',
	};
}

export default Constants;
