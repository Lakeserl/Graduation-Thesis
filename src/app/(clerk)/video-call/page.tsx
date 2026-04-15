'use client';

import React, { useEffect, useRef, useState, useCallback } from 'react';
import { useAuth } from '@clerk/nextjs';

interface TranslationResult {
  type: string;
  word?: string;
  confidence?: number;
  timestamp?: number;
  personalized?: boolean;
  status?: string;
  message?: string;
}

interface VideoRTCProps {
  fallbackRoute?: string;
}

/**
 * Real-time Sign Language Translation Video Call Component
 * 
 * Features:
 * - WebRTC video call with Google STUN servers
 * - MediaPipe skeleton extraction (pose + hand landmarks)
 * - Real-time WebSocket communication for VSL translation
 * - Auto-generated subtitles from sign language
 * - Regional model selection (Bắc/Trung/Nam)
 * - Personalized fine-tuned models
 */
export default function VideoRTCComponent({ fallbackRoute = '/profile' }: VideoRTCProps) {
  const { getToken } = useAuth();
  
  // Video/WebRTC refs
  const localVideoRef = useRef<HTMLVideoElement>(null);
  const remoteVideoRef = useRef<HTMLVideoElement>(null);
  const peerConnectionRef = useRef<RTCPeerConnection | null>(null);
  const dataChannelRef = useRef<RTCDataChannel | null>(null);
  
  // MediaPipe refs
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const mediaStreamRef = useRef<MediaStream | null>(null);
  
  // WebSocket ref
  const translationWSRef = useRef<WebSocket | null>(null);
  
  // State
  const [region, setRegion] = useState<'bac' | 'trung' | 'nam'>('bac');
  const [isCallActive, setIsCallActive] = useState(false);
  const [subtitles, setSubtitles] = useState<string[]>([]);
  const [confidence, setConfidence] = useState(0);
  const [isPersonalized, setIsPersonalized] = useState(false);
  const [connectionStatus, setConnectionStatus] = useState('idle');
  const [error, setError] = useState<string | null>(null);
  
  // MediaPipe Holistic
  const holisticRef = useRef<any>(null);
  const drawingUtilsRef = useRef<any>(null);

  // ═══════════════════════════════════════════════════════════════════════════
  // 1. Initialize MediaPipe
  // ═══════════════════════════════════════════════════════════════════════════

  useEffect(() => {
    const initMediaPipe = async () => {
      try {
        const mediapipe = await import('@mediapipe/tasks-vision');
        
        const holistic = await mediapipe.Holistic.createFromOptions(
          {
            baseOptions: {
              modelAssetPath: 'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision@0.10.2/wasm',
            },
            runningMode: 'LIVE_STREAM',
            numPoses: 1,
          }
        );
        
        holisticRef.current = holistic;
        logger('✅ MediaPipe initialized');
      } catch (e) {
        setError(`MediaPipe initialization failed: ${e}`);
        logger(`❌ MediaPipe error: ${e}`);
      }
    };

    initMediaPipe();
  }, []);

  // ═══════════════════════════════════════════════════════════════════════════
  // 2. Get user token and connect WebSocket
  // ═══════════════════════════════════════════════════════════════════════════

  const connectTranslationWebSocket = useCallback(async () => {
    try {
      const token = await getToken();
      if (!token) {
        setError('Failed to get authentication token');
        return;
      }

      const wsUrl = new URL(
        `ws://localhost:8000/ws/vsl/skeleton?token=${token}&region=${region}`,
        window.location.origin
      );

      const ws = new WebSocket(wsUrl.href);

      ws.onopen = () => {
        setConnectionStatus('translation_ws_open');
        logger(`✅ Translation WebSocket connected (region: ${region})`);
      };

      ws.onmessage = (event) => {
        try {
          const data: TranslationResult = JSON.parse(event.data);

          if (data.type === 'status') {
            logger(`📊 Status: ${data.status}`);
            setIsPersonalized(data.personalized ?? false);
          } else if (data.type === 'word' && data.word) {
            logger(`📝 Translation: "${data.word}" (${data.confidence?.toFixed(2)})`);
            
            // Add to subtitle queue
            setSubtitles(prev => {
              const updated = [...prev, data.word!];
              // Keep last 5 words
              return updated.slice(-5);
            });
            
            setConfidence(data.confidence ?? 0);

            // Auto-clear old subtitles after 3 seconds
            setTimeout(() => {
              setSubtitles(prev => prev.slice(1));
            }, 3000);
          } else if (data.type === 'error') {
            setError(data.message ?? 'Unknown error');
            logger(`❌ Error: ${data.message}`);
          }
        } catch (e) {
          logger(`⚠️ Failed to parse translation message: ${e}`);
        }
      };

      ws.onerror = (event) => {
        setError(`WebSocket error: ${event}`);
        logger(`❌ WebSocket error: ${event}`);
      };

      ws.onclose = () => {
        setConnectionStatus('translation_ws_closed');
        logger('❌ Translation WebSocket closed');
      };

      translationWSRef.current = ws;
    } catch (e) {
      setError(`WebSocket connection failed: ${e}`);
      logger(`❌ WebSocket error: ${e}`);
    }
  }, [getToken, region]);

  // ═══════════════════════════════════════════════════════════════════════════
  // 3. Start local video and extract skeleton data
  // ═══════════════════════════════════════════════════════════════════════════

  const startLocalVideo = useCallback(async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 1280 }, height: { ideal: 720 } },
        audio: true,
      });

      mediaStreamRef.current = stream;
      if (localVideoRef.current) {
        localVideoRef.current.srcObject = stream;
        localVideoRef.current.play();
      }

      setConnectionStatus('local_video_started');
      logger('✅ Local video started');

      // Start skeleton extraction
      if (holisticRef.current && canvasRef.current) {
        extractSkeletonContinuous();
      }
    } catch (e) {
      setError(`Failed to start video: ${e}`);
      logger(`❌ Video error: ${e}`);
    }
  }, []);

  // ═══════════════════════════════════════════════════════════════════════════
  // 4. Extract skeleton and send to translation service
  // ═══════════════════════════════════════════════════════════════════════════

  const extractSkeletonContinuous = useCallback(() => {
    if (!localVideoRef.current || !canvasRef.current || !holisticRef.current) {
      return;
    }

    const video = localVideoRef.current;
    const canvas = canvasRef.current;
    const ctx = canvas.getContext('2d');
    
    if (!ctx) return;

    const processFrame = () => {
      if (!video.srcObject) {
        requestAnimationFrame(processFrame);
        return;
      }

      try {
        // Detect pose landmarks
        const results = holisticRef.current?.detectForVideo(
          video,
          performance.now()
        );

        if (results && translationWSRef.current?.readyState === WebSocket.OPEN) {
          // Extract skeleton data
          const skeletonData = {
            pose_landmarks: results.poseLandmarks?.flatMap((lm: any) => [lm.x, lm.y, lm.z]) || Array(75).fill(0),
            left_hand_landmarks: results.leftHandLandmarks?.flatMap((lm: any) => [lm.x, lm.y, lm.z]) || Array(63).fill(0),
            right_hand_landmarks: results.rightHandLandmarks?.flatMap((lm: any) => [lm.x, lm.y, lm.z]) || Array(63).fill(0),
            timestamp: Date.now() / 1000,
          };

          // Send to translation service
          translationWSRef.current.send(JSON.stringify(skeletonData));
        }

        // Draw skeleton on canvas for visualization
        if (results && ctx) {
          canvas.width = video.videoWidth;
          canvas.height = video.videoHeight;
          ctx.drawImage(video, 0, 0);
          
          drawSkeleton(ctx, results, canvas.width, canvas.height);
        }
      } catch (e) {
        logger(`⚠️ Frame processing error: ${e}`);
      }

      requestAnimationFrame(processFrame);
    };

    requestAnimationFrame(processFrame);
  }, []);

  // Draw skeleton visualization
  const drawSkeleton = (
    ctx: CanvasRenderingContext2D,
    results: any,
    width: number,
    height: number
  ) => {
    // Draw pose skeleton
    if (results.poseLandmarks) {
      drawConnections(ctx, results.poseLandmarks, POSE_CONNECTIONS, width, height);
      drawLandmarks(ctx, results.poseLandmarks, '#FF6B6B', width, height);
    }

    // Draw hand landmarks
    if (results.leftHandLandmarks) {
      drawConnections(ctx, results.leftHandLandmarks, HAND_CONNECTIONS, width, height);
      drawLandmarks(ctx, results.leftHandLandmarks, '#4ECDC4', width, height);
    }
    if (results.rightHandLandmarks) {
      drawConnections(ctx, results.rightHandLandmarks, HAND_CONNECTIONS, width, height);
      drawLandmarks(ctx, results.rightHandLandmarks, '#95E1D3', width, height);
    }
  };

  const drawLandmarks = (
    ctx: CanvasRenderingContext2D,
    landmarks: any[],
    color: string,
    width: number,
    height: number
  ) => {
    landmarks.forEach((landmark, i) => {
      if (landmark.visibility && landmark.visibility < 0.5) return;
      
      const x = landmark.x * width;
      const y = landmark.y * height;
      
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(x, y, 4, 0, 2 * Math.PI);
      ctx.fill();
    });
  };

  const drawConnections = (
    ctx: CanvasRenderingContext2D,
    landmarks: any[],
    connections: number[][],
    width: number,
    height: number
  ) => {
    ctx.strokeStyle = '#FFFFFF';
    ctx.lineWidth = 2;
    
    connections.forEach(([start, end]) => {
      if (!landmarks[start] || !landmarks[end]) return;
      if ((landmarks[start].visibility ?? 1) < 0.5) return;
      if ((landmarks[end].visibility ?? 1) < 0.5) return;
      
      ctx.beginPath();
      ctx.moveTo(landmarks[start].x * width, landmarks[start].y * height);
      ctx.lineTo(landmarks[end].x * width, landmarks[end].y * height);
      ctx.stroke();
    });
  };

  // ═══════════════════════════════════════════════════════════════════════════
  // 5. WebRTC Setup
  // ═══════════════════════════════════════════════════════════════════════════

  const startCall = useCallback(async () => {
    try {
      await startLocalVideo();
      await connectTranslationWebSocket();

      // Setup WebRTC peer connection
      const peerConnection = new RTCPeerConnection({
        iceServers: [
          { urls: 'stun:stun.l.google.com:19302' },
          { urls: 'stun:stun1.l.google.com:19302' },
          { urls: 'stun:stun2.l.google.com:19302' },
          { urls: 'stun:stun3.l.google.com:19302' },
          { urls: 'stun:stun4.l.google.com:19302' },
        ],
      });

      // Add local stream
      if (mediaStreamRef.current) {
        mediaStreamRef.current.getTracks().forEach(track => {
          peerConnection.addTrack(track, mediaStreamRef.current!);
        });
      }

      // Handle remote stream
      peerConnection.ontrack = (event) => {
        if (remoteVideoRef.current) {
          remoteVideoRef.current.srcObject = event.streams[0];
        }
      };

      // Handle ICE candidates
      peerConnection.onicecandidate = (event) => {
        if (event.candidate) {
          logger(`🔄 ICE candidate: ${event.candidate.candidate}`);
        }
      };

      peerConnection.onconnectionstatechange = () => {
        setConnectionStatus(peerConnection.connectionState);
        logger(`📡 Connection state: ${peerConnection.connectionState}`);
      };

      peerConnectionRef.current = peerConnection;
      setIsCallActive(true);
      setConnectionStatus('call_active');
      logger('✅ Call started');
    } catch (e) {
      setError(`Failed to start call: ${e}`);
      logger(`❌ Call error: ${e}`);
    }
  }, [startLocalVideo, connectTranslationWebSocket]);

  const endCall = useCallback(() => {
    // Close WebRTC
    if (peerConnectionRef.current) {
      peerConnectionRef.current.close();
      peerConnectionRef.current = null;
    }

    // Close WebSocket
    if (translationWSRef.current) {
      translationWSRef.current.close();
      translationWSRef.current = null;
    }

    // Stop media
    if (mediaStreamRef.current) {
      mediaStreamRef.current.getTracks().forEach(track => track.stop());
      mediaStreamRef.current = null;
    }

    setIsCallActive(false);
    setConnectionStatus('idle');
    setSubtitles([]);
    logger('✅ Call ended');
  }, []);

  // ═══════════════════════════════════════════════════════════════════════════
  // Render
  // ═══════════════════════════════════════════════════════════════════════════

  return (
    <div className="w-full h-screen bg-gradient-to-br from-slate-900 to-slate-800 flex flex-col">
      {/* Header */}
      <div className="bg-slate-800 border-b border-slate-700 px-6 py-4">
        <div className="flex justify-between items-center">
          <div>
            <h1 className="text-2xl font-bold text-white">
              Vietnamese Sign Language Video Call
            </h1>
            <p className="text-sm text-slate-400 mt-1">
              {isPersonalized ? '🌟 Personalized Model' : '📊 Regional Model'} • 
              Region: {region.toUpperCase()} • 
              Status: {connectionStatus}
            </p>
          </div>
          
          {/* Region selector */}
          <select
            value={region}
            onChange={(e) => setRegion(e.target.value as any)}
            disabled={isCallActive}
            className="px-4 py-2 bg-slate-700 text-white rounded border border-slate-600 disabled:opacity-50"
          >
            <option value="bac">Bắc (North)</option>
            <option value="trung">Trung (Central)</option>
            <option value="nam">Nam (South)</option>
          </select>
        </div>
      </div>

      {/* Error display */}
      {error && (
        <div className="bg-red-900 border-b border-red-700 px-6 py-3 text-red-100">
          {error}
          <button
            onClick={() => setError(null)}
            className="ml-4 text-sm underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Video area */}
      <div className="flex-1 flex gap-4 p-6 overflow-hidden">
        {/* Local video + skeleton */}
        <div className="flex-1 flex flex-col gap-2">
          <div className="relative flex-1 bg-black rounded-lg overflow-hidden">
            <video
              ref={localVideoRef}
              autoPlay
              playsInline
              muted
              className="w-full h-full object-cover"
            />
            <canvas
              ref={canvasRef}
              className="absolute top-0 left-0 w-full h-full"
              style={{ display: isCallActive ? 'block' : 'none' }}
            />
            <div className="absolute top-4 left-4 bg-black/50 px-3 py-1 rounded text-xs text-white">
              You (Local)
            </div>
          </div>
        </div>

        {/* Remote video */}
        <div className="flex-1 flex flex-col gap-2">
          <div className="relative flex-1 bg-black rounded-lg overflow-hidden">
            <video
              ref={remoteVideoRef}
              autoPlay
              playsInline
              className="w-full h-full object-cover"
            />
            <div className="absolute top-4 left-4 bg-black/50 px-3 py-1 rounded text-xs text-white">
              Remote
            </div>
          </div>
        </div>
      </div>

      {/* Subtitles */}
      <div className="bg-slate-800 border-t border-slate-700 px-6 py-4 min-h-20">
        <div className="flex flex-col gap-2">
          <div className="text-xs text-slate-400 uppercase font-semibold">
            Real-time Subtitles (Confidence: {(confidence * 100).toFixed(0)}%)
          </div>
          <div className="flex flex-wrap gap-2">
            {subtitles.map((word, idx) => (
              <div
                key={idx}
                className="px-4 py-2 bg-blue-600 text-white rounded-lg text-lg font-medium animate-pulse"
              >
                {word}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Controls */}
      <div className="bg-slate-800 border-t border-slate-700 px-6 py-4 flex gap-4">
        {!isCallActive ? (
          <button
            onClick={startCall}
            className="flex-1 px-6 py-3 bg-green-600 hover:bg-green-700 text-white font-bold rounded-lg transition"
          >
            ✓ Start Call
          </button>
        ) : (
          <button
            onClick={endCall}
            className="flex-1 px-6 py-3 bg-red-600 hover:bg-red-700 text-white font-bold rounded-lg transition"
          >
            ✕ End Call
          </button>
        )}
      </div>
    </div>
  );
}

// ═══════════════════════════════════════════════════════════════════════════
// Utilities
// ═══════════════════════════════════════════════════════════════════════════

const logger = (msg: string) => {
  console.log(`[VSL] ${msg}`);
};

// MediaPipe connection definitions
const POSE_CONNECTIONS = [
  [0, 1], [0, 4], [1, 2], [2, 3], [3, 7],
  [4, 5], [5, 6], [6, 8], [9, 10],
  [11, 12], [11, 13], [13, 15], [12, 14], [14, 16],
  [11, 23], [12, 24], [23, 24], [23, 25], [24, 26],
];

const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [17, 18], [18, 19], [19, 20],
];
