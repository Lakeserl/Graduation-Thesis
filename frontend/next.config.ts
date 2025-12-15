import type { NextConfig } from 'next';

const nextConfig: NextConfig = {
	/* config options here */
	transpilePackages: [
		'@mediapipe/camera_utils',
		'@mediapipe/control_utils',
		'@mediapipe/drawing_utils',
		'@mediapipe/hands',
		'@mediapipe/holistic',
	],
};

export default nextConfig;
