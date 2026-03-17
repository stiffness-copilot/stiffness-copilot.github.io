/**
 * Visualization Player for Stiffness Copilot
 * Synchronizes multiple video views, 3D world, force chart, and timeline
 */

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';

class VizPlayer {
    constructor() {
        // DOM Elements
        this.videos = {
            third1: document.getElementById('viz-video-third1'),
            third2: document.getElementById('viz-video-third2')
        };

        this.playBtn = document.getElementById('viz-play-btn');
        this.restartBtn = document.getElementById('viz-restart-btn');
        this.timeDisplay = document.getElementById('viz-time-display');
        this.timeline = document.getElementById('viz-timeline');
        this.timelineProgress = document.getElementById('viz-timeline-progress');
        this.timelineHandle = document.getElementById('viz-timeline-handle');
        this.speedSelect = document.getElementById('viz-speed');
        this.container3d = document.getElementById('viz-3d-container');
        this.chartCanvas = document.getElementById('viz-force-chart');

        // State
        this.isPlaying = false;
        this.duration = 10; // Will be updated from video
        this.currentTime = 0;
        this.playbackRate = 1;
        this.isDragging = false;

        // Data
        this.forceData = [];
        this.worldData = [];
        this.currentExperiment = 'copilot_vase';

        // Three.js
        this.scene = null;
        this.camera = null;
        this.renderer = null;
        this.controls = null;
        this.ellipsoidMesh = null;
        this.ellipsoidWire = null;
        this.imagePlaneMesh = null;

        // Hidden wrist video for 3D image plane texture
        this.wristVideo = null;
        this.wristTexture = null;

        // Chart.js
        this.chart = null;
        this.chartMarker = null;

        this.init();
    }

    init() {
        this.setupVideos();
        this.setupControls();
        this.setupTimeline();
        this.setup3DView();
        this.setupChart();
        this.setupKeyboardControls();
        this.setupTabSwitching();
        this.loadExperimentData(this.currentExperiment);

        // Start animation loop
        this.animate();
    }

    setupVideos() {
        Object.values(this.videos).forEach(video => {
            if (video) {
                video.addEventListener('loadedmetadata', () => {
                    if (video.duration && isFinite(video.duration)) {
                        this.duration = video.duration;
                        this.updateTimeDisplay();
                    }
                });

                video.addEventListener('canplay', () => {
                    const panel = video.closest('.viz-panel-content');
                    const placeholder = panel && panel.querySelector('.video-placeholder');
                    if (placeholder) placeholder.style.display = 'none';

                    // If the player is already playing, start this video too.
                    // Don't set video.currentTime here — the seek drops readyState
                    // and causes a canplay/waiting loop. syncVideosToTime() handles drift.
                    if (this.isPlaying && video.paused) {
                        video.playbackRate = this.playbackRate;
                        video.play().catch(() => {});
                    }
                });

                video.addEventListener('error', () => {
                    const panel = video.closest('.viz-panel-content');
                    const placeholder = panel && panel.querySelector('.video-placeholder');
                    if (placeholder) placeholder.style.display = 'flex';
                });
            }
        });
    }

    setupControls() {
        // Play/Pause button
        this.playBtn.addEventListener('click', () => this.togglePlay());

        // Restart button
        this.restartBtn.addEventListener('click', () => this.restart());

        // Speed control
        this.speedSelect.addEventListener('change', (e) => {
            this.playbackRate = parseFloat(e.target.value);
            Object.values(this.videos).forEach(video => {
                if (video) video.playbackRate = this.playbackRate;
            });
        });
    }

    setupTimeline() {
        // Mouse/touch events for timeline
        this.timeline.addEventListener('mousedown', (e) => this.startDrag(e));
        this.timeline.addEventListener('touchstart', (e) => this.startDrag(e));

        document.addEventListener('mousemove', (e) => this.drag(e));
        document.addEventListener('touchmove', (e) => this.drag(e));

        document.addEventListener('mouseup', () => this.endDrag());
        document.addEventListener('touchend', () => this.endDrag());

        // Click to seek
        this.timeline.addEventListener('click', (e) => {
            if (!this.isDragging) {
                this.seekFromEvent(e);
            }
        });
    }

    startDrag(e) {
        this.isDragging = true;
        this.wasPlaying = this.isPlaying;
        if (this.isPlaying) {
            this.pause();
        }
        this.seekFromEvent(e);
    }

    drag(e) {
        if (this.isDragging) {
            this.seekFromEvent(e);
        }
    }

    endDrag() {
        if (this.isDragging) {
            this.isDragging = false;
            if (this.wasPlaying) {
                this.play();
            }
        }
    }

    seekFromEvent(e) {
        const rect = this.timeline.getBoundingClientRect();
        const clientX = e.touches ? e.touches[0].clientX : e.clientX;
        let percent = (clientX - rect.left) / rect.width;
        percent = Math.max(0, Math.min(1, percent));
        this.seek(percent * this.duration);
    }

    seek(time) {
        this.currentTime = Math.max(0, Math.min(time, this.duration));

        Object.values(this.videos).forEach(video => {
            if (video && video.readyState >= 1) {
                video.currentTime = this.currentTime;
            }
        });

        // Sync wrist video on seek
        if (this.wristVideo && this.wristVideo.readyState >= 1) {
            this.wristVideo.currentTime = this.currentTime;
        }

        this.updateUI();
    }

    togglePlay() {
        if (this.isPlaying) {
            this.pause();
        } else {
            this.play();
        }
    }

    play() {
        this.isPlaying = true;
        this.lastTime = performance.now();
        this.playBtn.innerHTML = '<i class="fas fa-pause"></i>';

        // Attempt to start all videos immediately
        this.ensureVideosPlaying();
    }

    ensureVideosPlaying() {
        const allVideos = [...Object.values(this.videos), this.wristVideo];
        allVideos.forEach(video => {
            if (!video) return;
            if (video.paused && video.readyState >= 2) {
                video.playbackRate = this.playbackRate;
                // Don't set video.currentTime here — the seek drops readyState
                // and causes a canplay/waiting loop. syncVideosToTime() handles drift.
                video.play().catch(() => {});
            }
        });
    }

    pause() {
        this.isPlaying = false;
        this.playBtn.innerHTML = '<i class="fas fa-play"></i>';

        Object.values(this.videos).forEach(video => {
            if (video) video.pause();
        });

        // Also pause wrist video
        if (this.wristVideo) this.wristVideo.pause();
    }

    restart() {
        this.seek(0);
        if (!this.isPlaying) {
            this.play();
        }
    }

    updateUI() {
        const percent = (this.currentTime / this.duration) * 100;

        // Update timeline
        this.timelineProgress.style.width = `${percent}%`;
        this.timelineHandle.style.left = `${percent}%`;

        // Update time display
        this.updateTimeDisplay();

        // Update chart marker
        this.updateChartMarker();

        // Update 3D view (ellipsoid + image plane)
        this.update3DView();
    }

    updateTimeDisplay() {
        const formatTime = (t) => {
            const mins = Math.floor(t / 60);
            const secs = (t % 60).toFixed(1);
            return `${mins}:${secs.padStart(4, '0')}`;
        };
        this.timeDisplay.textContent = `${formatTime(this.currentTime)} / ${formatTime(this.duration)}`;
    }

    setupKeyboardControls() {
        document.addEventListener('keydown', (e) => {
            // Only handle if not in an input
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'SELECT') return;

            switch (e.code) {
                case 'Space':
                    e.preventDefault();
                    this.togglePlay();
                    break;
                case 'ArrowLeft':
                    e.preventDefault();
                    this.seek(this.currentTime - 1);
                    break;
                case 'ArrowRight':
                    e.preventDefault();
                    this.seek(this.currentTime + 1);
                    break;
                case 'Home':
                    e.preventDefault();
                    this.seek(0);
                    break;
                case 'End':
                    e.preventDefault();
                    this.seek(this.duration);
                    break;
            }
        });
    }

    setupTabSwitching() {
        // Two-dimensional tabs: condition × task
        this.activeCondition = 'copilot';
        this.activeTask = 'vase';
        this.summaryEl = document.getElementById('experiment-summary');
        this.conditionDescEl = document.getElementById('condition-description');
        this.panelNoteEl = document.getElementById('viz-panel-note');

        // Condition descriptions
        this.conditionDescMap = {
            copilot: 'Stiffness Copilot adjusts the robot stiffness based on visual context. The ellipsoid below visualizes the predicted stiffness.',
            low: 'The robot maintains a constant low stiffness in all directions, shown as a small ellipsoid.',
            high: 'The robot maintains a constant high stiffness in all directions, shown as a large ellipsoid.'
        };

        // Panel note text per condition
        this.panelNoteMap = {
            copilot: 'Robot stiffness was dynamically predicted by Stiffness Copilot. A longer ellipsoid axis indicates greater stiffness along that direction.',
            low: 'Robot stiffness was constantly low. The small sphere indicates low stiffness in all directions.',
            high: 'Robot stiffness was constantly high. The large sphere indicates high stiffness in all directions.'
        };

        // Summary descriptions: condition → task → text
        this.summaryMap = {
            copilot: {
                vase: 'The robot remained compliant perpendicular to the contact surface.',
                peg: 'The robot was stiff while picking up the block and compliant during peg insertion.',
                cabinet: 'The robot was stiff along the opening direction and compliant in other directions.'
            },
            low: {
                vase: 'Slow movement.',
                peg: 'Slow movement.',
                cabinet: 'Slow movement.'
            },
            high: {
                vase: 'Large contact force caused the robot to slip.',
                peg: 'Large contact force.',
                cabinet: 'Large contact force triggered the robot\'s emergency stop.'
            }
        };

        // Force chart y-axis range per task
        this.forceYMaxMap = {
            vase: 120,
            peg: 50,
            cabinet: 250
        };

        document.querySelectorAll('.tab-btn[data-condition]').forEach(btn => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.tab-btn[data-condition]').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                this.activeCondition = btn.dataset.condition;
                this.updateSummary();
                this.loadExperimentData(`${this.activeCondition}_${this.activeTask}`);
            });
        });

        document.querySelectorAll('.tab-btn[data-task]').forEach(btn => {
            btn.addEventListener('click', () => {
                document.querySelectorAll('.tab-btn[data-task]').forEach(b => b.classList.remove('active'));
                btn.classList.add('active');
                this.activeTask = btn.dataset.task;
                this.updateSummary();
                this.loadExperimentData(`${this.activeCondition}_${this.activeTask}`);
            });
        });
    }

    updateSummary() {
        if (this.summaryEl) {
            const conditionNames = {
                copilot: 'Stiffness Copilot',
                low: 'Low Stiffness',
                high: 'High Stiffness'
            };
            const taskNames = {
                vase: 'Vase Wiping',
                peg: 'Peg-in-Hole',
                cabinet: 'Cabinet Door Opening'
            };
            const desc = this.summaryMap[this.activeCondition]?.[this.activeTask] || '';
            const prefix = `${conditionNames[this.activeCondition]} in ${taskNames[this.activeTask]}`;
            this.summaryEl.innerHTML = `<strong>${prefix}:</strong> ${desc}`;
        }
        if (this.conditionDescEl) {
            const desc = this.conditionDescMap[this.activeCondition] || '';
            this.conditionDescEl.textContent = desc;
        }
        if (this.panelNoteEl) {
            this.panelNoteEl.textContent = this.panelNoteMap[this.activeCondition] || '';
        }
    }

    loadExperimentData(experiment) {
        this.currentExperiment = experiment;

        // Map condition names to file prefixes
        const conditionFileMap = {
            copilot: 'variable',
            low: 'low',
            high: 'high'
        };
        const filePrefix = conditionFileMap[this.activeCondition] || this.activeCondition;
        const fileExperiment = `${filePrefix}_${this.activeTask}`;

        // Update video sources
        const videoBase = `static/videos/${fileExperiment}`;
        if (this.videos.third1) {
            this.videos.third1.querySelector('source').src = `${videoBase}_third1.mp4`;
            this.videos.third1.load();
        }
        if (this.videos.third2) {
            this.videos.third2.querySelector('source').src = `${videoBase}_third2.mp4`;
            this.videos.third2.load();
        }

        // Load wrist video for 3D image plane texture
        if (this.wristVideo) {
            this.wristVideo.src = `${videoBase}_wrist.mp4`;
            this.wristVideo.load();
        }

        // Load force data
        fetch(`static/data/${fileExperiment}_force.json`)
            .then(res => res.json())
            .then(data => {
                this.forceData = data;
                this.updateChart();
            })
            .catch(() => {
                // Use demo data if file not found
                this.forceData = this.generateDemoForceData();
                this.updateChart();
            });

        // Load 3D world data (stiffness ellipsoid + wrist image plane)
        fetch(`static/data/${fileExperiment}_world.json`)
            .then(res => res.json())
            .then(data => {
                this.worldData = data;
            })
            .catch(() => {
                this.worldData = this.generateDemoWorldData();
            });

        // Reset playback
        this.duration = 10; // Reset, will be updated by loadedmetadata
        this.pause();
        this.seek(0);
    }

    generateDemoForceData() {
        // Generate demo force data for demonstration
        const data = [];
        const duration = 10;
        const fps = 30;
        for (let i = 0; i <= duration * fps; i++) {
            const t = i / fps;
            // Simulate force with some variation
            const baseForce = 5 + Math.sin(t * 2) * 3;
            const noise = (Math.random() - 0.5) * 2;
            const spike = t > 3 && t < 4 ? 10 : 0; // Contact event
            data.push({
                t: t,
                fx: baseForce + noise + spike,
                fy: baseForce * 0.5 + noise * 0.5,
                fz: baseForce * 0.3 + noise * 0.3
            });
        }
        return data;
    }

    generateDemoWorldData() {
        const data = [];
        const duration = 10;
        const fps = 10;
        for (let i = 0; i <= duration * fps; i++) {
            const t = i / fps;
            const angle = t * 0.5;
            data.push({
                t,
                tx: Math.cos(angle) * 0.3, ty: Math.sin(angle) * 0.3, tz: 0.5,
                qx: 0, qy: 0, qz: 0, qw: 1,
                sx: 0.05 + Math.sin(t) * 0.02,
                sy: 0.05 + Math.cos(t) * 0.02,
                sz: 0.03,
                verts: [
                    [0.1, 0.1, 0.4], [0.1, -0.1, 0.4],
                    [-0.1, -0.1, 0.4], [-0.1, 0.1, 0.4]
                ]
            });
        }
        return data;
    }

    setup3DView() {
        if (!this.container3d) return;

        const width = this.container3d.clientWidth;
        const height = this.container3d.clientHeight || 280;

        // Scene
        this.scene = new THREE.Scene();
        this.scene.background = new THREE.Color(0x1a1a2e);

        // Camera — RDF coordinate system (X-right, Y-down, Z-forward)
        this.camera = new THREE.PerspectiveCamera(50, width / height, 0.01, 100);
        this.camera.position.set(-0.6, -0.6, -0.6);
        this.camera.up.set(0, -1, 0);  // Y-down

        // Renderer
        this.renderer = new THREE.WebGLRenderer({ antialias: true });
        this.renderer.setSize(width, height);
        this.renderer.setPixelRatio(window.devicePixelRatio);
        this.container3d.appendChild(this.renderer.domElement);

        // OrbitControls
        this.controls = new OrbitControls(this.camera, this.renderer.domElement);
        this.controls.target.set(0, 0, 0.3);
        this.controls.enableDamping = true;
        this.controls.dampingFactor = 0.05;
        this.controls.minDistance = 0.3;
        this.controls.maxDistance = 3;
        this.controls.update();

        // Lights
        const ambientLight = new THREE.AmbientLight(0xffffff, 0.5);
        this.scene.add(ambientLight);
        const dirLight1 = new THREE.DirectionalLight(0xffffff, 0.8);
        dirLight1.position.set(1, 1, 1);
        this.scene.add(dirLight1);
        const dirLight2 = new THREE.DirectionalLight(0xffffff, 0.4);
        dirLight2.position.set(-1, -1, 1);
        this.scene.add(dirLight2);

        // Coordinate axes at origin
        this.createAxes(0.3);

        // Stiffness ellipsoid (sphere scaled by half_sizes)
        const ellipsoidGeo = new THREE.SphereGeometry(1, 32, 32);
        const ellipsoidMat = new THREE.MeshPhongMaterial({
            color: 0x69f0ae, transparent: true, opacity: 0.7, shininess: 100
        });
        this.ellipsoidMesh = new THREE.Mesh(ellipsoidGeo, ellipsoidMat);
        this.ellipsoidMesh.scale.set(0, 0, 0);
        this.scene.add(this.ellipsoidMesh);

        // Image plane — fixed PlaneGeometry at z=0.5 (in front, Z-forward)
        const planeGeo = new THREE.PlaneGeometry(0.8, 0.6);
        const planeMat = new THREE.MeshBasicMaterial({
            color: 0x333333, side: THREE.DoubleSide
        });
        this.imagePlaneMesh = new THREE.Mesh(planeGeo, planeMat);
        this.imagePlaneMesh.position.set(0, 0, 0.5);
        this.scene.add(this.imagePlaneMesh);

        // Create hidden wrist video element for texture
        this.setupWristVideo();

        // Handle resize
        window.addEventListener('resize', () => this.onResize3D());
    }

    createAxes(length) {
        // X axis (red)
        const xGeo = new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(0, 0, 0), new THREE.Vector3(length, 0, 0)
        ]);
        this.scene.add(new THREE.Line(xGeo, new THREE.LineBasicMaterial({ color: 0xff0000 })));

        // Y axis (green)
        const yGeo = new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, length, 0)
        ]);
        this.scene.add(new THREE.Line(yGeo, new THREE.LineBasicMaterial({ color: 0x00ff00 })));

        // Z axis (blue)
        const zGeo = new THREE.BufferGeometry().setFromPoints([
            new THREE.Vector3(0, 0, 0), new THREE.Vector3(0, 0, length)
        ]);
        this.scene.add(new THREE.Line(zGeo, new THREE.LineBasicMaterial({ color: 0x0000ff })));
    }

    setupWristVideo() {
        // Create a hidden video element for the wrist camera
        this.wristVideo = document.createElement('video');
        this.wristVideo.muted = true;
        this.wristVideo.playsInline = true;
        this.wristVideo.preload = 'auto';
        this.wristVideo.loop = false;
        this.wristVideo.style.display = 'none';
        document.body.appendChild(this.wristVideo);

        // Create a video texture
        this.wristTexture = new THREE.VideoTexture(this.wristVideo);
        this.wristTexture.minFilter = THREE.LinearFilter;
        this.wristTexture.magFilter = THREE.LinearFilter;
        this.wristTexture.format = THREE.RGBAFormat;

        // Flip vertically (matching reference)
        this.wristTexture.wrapT = THREE.RepeatWrapping;
        this.wristTexture.repeat.y = -1;
        this.wristTexture.offset.y = 1;

        // When wrist video has loaded, update the image plane material
        this.wristVideo.addEventListener('loadeddata', () => {
            this.imagePlaneMesh.material.dispose();
            this.imagePlaneMesh.material = new THREE.MeshBasicMaterial({
                map: this.wristTexture,
                side: THREE.DoubleSide
            });
        });
    }

    onResize3D() {
        if (!this.container3d || !this.renderer || !this.camera) return;

        const width = this.container3d.clientWidth;
        const height = this.container3d.clientHeight || 280;

        this.camera.aspect = width / height;
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(width, height);
    }

    update3DView() {
        if (!this.ellipsoidMesh || !this.worldData.length) return;

        const point = this.findDataAtTime(this.worldData, this.currentTime);
        if (!point) return;

        // Update stiffness ellipsoid — direct RDF coordinates, no remapping
        if (point.sx !== undefined) {
            this.ellipsoidMesh.scale.set(point.sx * 1.5, point.sy * 1.5, point.sz * 1.5);
        }
        if (point.qw !== undefined) {
            // Quaternion format from Rerun: [x, y, z, w]
            this.ellipsoidMesh.quaternion.set(point.qx, point.qy, point.qz, point.qw);
        }

        // Sync wrist video time with main playback
        if (this.wristVideo && this.wristVideo.readyState >= 2) {
            if (Math.abs(this.wristVideo.currentTime - this.currentTime) > 0.15) {
                this.wristVideo.currentTime = this.currentTime;
            }
            if (this.isPlaying && this.wristVideo.paused) {
                this.wristVideo.playbackRate = this.playbackRate;
                this.wristVideo.play().catch(() => {});
            } else if (!this.isPlaying && !this.wristVideo.paused) {
                this.wristVideo.pause();
            }
        }
    }

    setupChart() {
        if (!this.chartCanvas) return;

        const ctx = this.chartCanvas.getContext('2d');

        // Custom plugin to draw vertical time indicator line
        const verticalLinePlugin = {
            id: 'verticalLine',
            afterDraw: (chart) => {
                if (chart._currentTimeX == null) return;
                const ctx = chart.ctx;
                const yAxis = chart.scales.y;
                const x = chart._currentTimeX;

                ctx.save();
                ctx.beginPath();
                ctx.moveTo(x, yAxis.top);
                ctx.lineTo(x, yAxis.bottom);
                ctx.lineWidth = 2;
                ctx.strokeStyle = '#ffd93d';
                ctx.stroke();
                ctx.restore();
            }
        };

        this.chart = new Chart(ctx, {
            type: 'line',
            data: {
                labels: [],
                datasets: [
                    {
                        label: '|F|',
                        data: [],
                        borderColor: '#4ecdc4',
                        backgroundColor: 'rgba(78, 205, 196, 0.15)',
                        fill: true,
                        tension: 0.1,
                        pointRadius: 0,
                        borderWidth: 1.5
                    }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                animation: { duration: 0 },
                layout: { padding: { top: 2, right: 4, bottom: 0, left: 0 } },
                interaction: { enabled: false },
                scales: {
                    x: {
                        display: true,
                        title: { display: false },
                        ticks: {
                            color: '#9ca3af',
                            font: { size: 9 },
                            maxTicksLimit: 6,
                            maxRotation: 0
                        },
                        grid: { color: 'rgba(255,255,255,0.05)' }
                    },
                    y: {
                        display: true,
                        title: { display: false },
                        ticks: {
                            color: '#9ca3af',
                            font: { size: 9 },
                            maxTicksLimit: 5
                        },
                        grid: { color: 'rgba(255,255,255,0.05)' },
                        min: 0
                    }
                },
                plugins: {
                    legend: {
                        display: false
                    },
                    title: {
                        display: false
                    },
                    tooltip: {
                        enabled: false
                    }
                }
            },
            plugins: [verticalLinePlugin]
        });
    }

    updateChart() {
        if (!this.chart || !this.forceData.length) return;

        // Subsample data for performance
        const maxPoints = 200;
        const step = Math.max(1, Math.floor(this.forceData.length / maxPoints));
        const sampledData = this.forceData.filter((_, i) => i % step === 0);

        this.chart.data.labels = sampledData.map(d => d.t.toFixed(2));
        this.chart.data.datasets[0].data = sampledData.map(d =>
            Math.sqrt(d.fx * d.fx + d.fy * d.fy + d.fz * d.fz)
        );

        // Set y-axis range based on active task
        const yMax = this.forceYMaxMap?.[this.activeTask] || 150;
        this.chart.options.scales.y.max = yMax;

        this.chart.update('none');
    }

    updateChartMarker() {
        if (!this.chart || !this.forceData.length) return;

        const point = this.findDataAtTime(this.forceData, this.currentTime);
        if (!point) return;

        const mag = Math.sqrt(point.fx * point.fx + point.fy * point.fy + point.fz * point.fz);

        // Compute pixel X position for the vertical line
        const xScale = this.chart.scales.x;
        if (xScale) {
            // Find the label index closest to current time
            const labels = this.chart.data.labels;
            let closestIdx = 0;
            let closestDist = Infinity;
            for (let i = 0; i < labels.length; i++) {
                const dist = Math.abs(parseFloat(labels[i]) - this.currentTime);
                if (dist < closestDist) {
                    closestDist = dist;
                    closestIdx = i;
                }
            }
            this.chart._currentTimeX = xScale.getPixelForValue(closestIdx);
        }

        this.chart.options.plugins.title = {
            display: true,
            text: `|F| = ${mag.toFixed(1)} N`,
            color: '#ffd93d',
            font: { size: 10 },
            padding: { top: 0, bottom: 2 }
        };
        this.chart.update('none');
    }

    findDataAtTime(data, time) {
        if (!data.length) return null;

        // Binary search for closest time
        let left = 0;
        let right = data.length - 1;

        while (left < right) {
            const mid = Math.floor((left + right) / 2);
            if (data[mid].t < time) {
                left = mid + 1;
            } else {
                right = mid;
            }
        }

        // Return closest point
        if (left > 0 && Math.abs(data[left - 1].t - time) < Math.abs(data[left].t - time)) {
            return data[left - 1];
        }
        return data[left];
    }

    syncVideosToTime() {
        Object.values(this.videos).forEach(video => {
            if (video && video.readyState >= 2) {
                // Only force-sync if drift exceeds 0.15s
                if (Math.abs(video.currentTime - this.currentTime) > 0.15) {
                    video.currentTime = this.currentTime;
                }
            }
        });
    }

    animate() {
        requestAnimationFrame(() => this.animate());

        if (this.isPlaying) {
            // Every frame: if a video is ready but paused, start it
            this.ensureVideosPlaying();

            // Try to read time from the first ready video for accuracy
            let usedVideoTime = false;
            for (const video of Object.values(this.videos)) {
                if (video && video.readyState >= 2 && !video.paused && video.currentTime > 0.01) {
                    this.currentTime = video.currentTime;
                    usedVideoTime = true;
                    break;
                }
            }

            // Fallback to JS timer only if at least one video is actively playing.
            // If no video has started yet, don't advance time — it would cause
            // ensureVideosPlaying/syncVideosToTime to seek the video every frame,
            // triggering an infinite canplay/waiting loop.
            if (!usedVideoTime) {
                const anyVideoPlaying = Object.values(this.videos).some(
                    v => v && !v.paused && v.readyState >= 2
                );
                const now = performance.now();
                if (anyVideoPlaying) {
                    const delta = (now - this.lastTime) / 1000 * this.playbackRate;
                    this.currentTime += delta;
                }
                this.lastTime = now;
            }

            // Stop at end
            if (this.currentTime >= this.duration) {
                this.currentTime = this.duration;
                this.pause();
            }

            // Keep all videos in sync
            this.syncVideosToTime();
            this.updateUI();
        }

        // Update Three.js
        if (this.controls) {
            this.controls.update();
        }
        if (this.renderer && this.scene && this.camera) {
            this.renderer.render(this.scene, this.camera);
        }
    }
}

// Initialize player when DOM is ready
document.addEventListener('DOMContentLoaded', () => {
    window.vizPlayer = new VizPlayer();
});
