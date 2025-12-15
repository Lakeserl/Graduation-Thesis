'use client';

import { useEffect, useRef, useState } from 'react';
import type { Hands, Results } from '@mediapipe/hands';

interface HandTrackingProps {
	onLandmarksDetected?: (landmarks: number[][]) => void;
	enabled?: boolean;
}

export default function HandTracking({
	onLandmarksDetected,
	enabled = true,
}: HandTrackingProps) {
	const videoRef = useRef<HTMLVideoElement>(null);
	const canvasRef = useRef<HTMLCanvasElement>(null);
	const handsRef = useRef<Hands | null>(null);
	const cameraRef = useRef<any>(null);
	const [isLoading, setIsLoading] = useState(true);
	const [error, setError] = useState<string | null>(null);

	useEffect(() => {
		if (!enabled) return;

		const initializeHandTracking = async () => {
			try {
				if (!videoRef.current || !canvasRef.current) return;

				const { Camera } = await import('@mediapipe/camera_utils');
				const { Hands: HandsClass, HAND_CONNECTIONS } = await import(
					'@mediapipe/hands'
				);
				const { drawConnectors, drawLandmarks } = await import(
					'@mediapipe/drawing_utils'
				);

				const onResults = (results: Results) => {
					if (!canvasRef.current) return;

					const canvasCtx = canvasRef.current.getContext('2d');
					if (!canvasCtx) return;

					// Clear canvas
					canvasCtx.save();
					canvasCtx.clearRect(
						0,
						0,
						canvasRef.current.width,
						canvasRef.current.height
					);
					canvasCtx.drawImage(
						results.image,
						0,
						0,
						canvasRef.current.width,
						canvasRef.current.height
					);

					if (results.multiHandLandmarks) {
						for (const landmarks of results.multiHandLandmarks) {
							// Draw hand landmarks
							drawConnectors(canvasCtx, landmarks, HAND_CONNECTIONS, {
								color: '#00FF00',
								lineWidth: 5,
							});
							drawLandmarks(canvasCtx, landmarks, {
								color: '#FF0000',
								lineWidth: 2,
							});

							// Extract 21 landmarks and send to callback
							if (onLandmarksDetected) {
								const landmarkArray = landmarks.map((landmark) => [
									landmark.x,
									landmark.y,
									landmark.z,
								]);
								onLandmarksDetected(landmarkArray);
							}
						}
					}

					canvasCtx.restore();
				};

				// Initialize MediaPipe Hands
				const hands = new HandsClass({
					locateFile: (file) => {
						return `https://cdn.jsdelivr.net/npm/@mediapipe/hands/${file}`;
					},
				});

				hands.setOptions({
					maxNumHands: 2,
					modelComplexity: 1,
					minDetectionConfidence: 0.5,
					minTrackingConfidence: 0.5,
				});

				hands.onResults(onResults);
				handsRef.current = hands;

				// Initialize camera
				const camera = new Camera(videoRef.current, {
					onFrame: async () => {
						if (videoRef.current && handsRef.current) {
							await handsRef.current.send({ image: videoRef.current });
						}
					},
					width: 640,
					height: 480,
				});

				await camera.start();
				cameraRef.current = camera;
				setIsLoading(false);
			} catch (err) {
				console.error('Failed to initialize hand tracking:', err);
				setError('Failed to initialize hand tracking');
				setIsLoading(false);
			}
		};

		initializeHandTracking();

		return () => {
			if (cameraRef.current) {
				cameraRef.current.stop();
			}
			if (handsRef.current) {
				handsRef.current.close();
			}
		};
	}, [enabled, onLandmarksDetected]);

	if (!enabled) {
		return null;
	}

	return (
		<div className="relative">
			{isLoading && (
				<div className="absolute inset-0 flex items-center justify-center bg-gray-900 bg-opacity-75 rounded-lg z-10">
					<div className="text-white">Initializing hand tracking...</div>
				</div>
			)}
			{error && (
				<div className="absolute inset-0 flex items-center justify-center bg-red-900 bg-opacity-75 rounded-lg z-10">
					<div className="text-white">{error}</div>
				</div>
			)}
			<video ref={videoRef} className="hidden" playsInline />
			<canvas
				ref={canvasRef}
				width={640}
				height={480}
				className="w-full h-full rounded-lg"
			/>
		</div>
	);
}
