/**
 * HandView: 3D hand model (Three.js) driven by the live wrist angle, roll and grip.
 *
 * Coordinate mapping (see docs/ARCHITECTURE.md, sensor mounting):
 *   sensor x (fingertips)          -> three.js +x
 *   sensor z (out of back of hand) -> three.js +y (up)
 *   sensor y (thumb side)          -> three.js -z
 * Wrist flexion (+) is a rotation about sensor +y = three.js -z, so the hand
 * group is rotated by -angle about z. Roll about the forearm axis (sensor x) is a
 * rotation about three.js +x. The forearm is fixed, as required for the measurement.
 *
 * The model is built from simple primitives (boxes, capsules, cylinders), so no
 * 3D model file is needed. Rendering only happens while the view is visible.
 */

import * as THREE from "../../vendor/three/three.module.js";

const DEG = Math.PI / 180;

function capsule(radius, length, material) {
    const mesh = new THREE.Mesh(new THREE.CapsuleGeometry(radius, length, 6, 12), material);
    mesh.rotation.z = -Math.PI / 2;      // capsule along +x
    mesh.position.x = length / 2;
    mesh.castShadow = true;
    return mesh;
}

/** A finger = chain of joints; each joint group rotates about z to bend the finger. */
function buildFinger(lengths, radius, material) {
    const root = new THREE.Group();
    const joints = [];
    let parent = root;
    for (const length of lengths) {
        const joint = new THREE.Group();
        parent.add(joint);
        joint.add(capsule(radius, length, material));
        const next = new THREE.Group();
        next.position.x = length + radius * 0.6;
        joint.add(next);
        joints.push(joint);
        parent = next;
        radius *= 0.9;
    }
    return { root, joints };
}

export class HandView {
    constructor(container, { showAxes = true, interactive = true } = {}) {
        this.container = container;
        this.target = { angle: 0, roll: 0, grip: 0 };
        this.current = { angle: 0, roll: 0, grip: 0 };
        this.cameraState = { theta: 0.55, phi: 1.1, radius: 6.4 };

        this.renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
        this.renderer.shadowMap.enabled = true;
        container.appendChild(this.renderer.domElement);

        this.scene = new THREE.Scene();
        this.camera = new THREE.PerspectiveCamera(38, 1, 0.1, 100);
        this._buildScene(showAxes);
        if (interactive) { this._bindControls(); }

        new ResizeObserver(() => this._resize()).observe(container);
        this._resize();
        this._updateCamera();
        const loop = () => { this._frame(); requestAnimationFrame(loop); };
        requestAnimationFrame(loop);
    }

    _buildScene(showAxes) {
        const scene = this.scene;
        scene.add(new THREE.HemisphereLight(0xcfe8ff, 0x0b1528, 1.6));
        const key = new THREE.DirectionalLight(0xffffff, 2.2);
        key.position.set(3, 6, 4);
        key.castShadow = true;
        key.shadow.mapSize.set(1024, 1024);
        scene.add(key);
        const rim = new THREE.DirectionalLight(0x22d3ee, 1.2);
        rim.position.set(-4, 2, -5);
        scene.add(rim);

        const grid = new THREE.GridHelper(12, 24, 0x1f3a63, 0x14284a);
        grid.position.y = -1.05;
        scene.add(grid);
        const floor = new THREE.Mesh(new THREE.PlaneGeometry(12, 12),
            new THREE.ShadowMaterial({ opacity: 0.35 }));
        floor.rotation.x = -Math.PI / 2;
        floor.position.y = -1.04;
        floor.receiveShadow = true;
        scene.add(floor);

        const skin = new THREE.MeshStandardMaterial({ color: 0xd9e2ec, roughness: 0.55, metalness: 0.05 });
        const sleeve = new THREE.MeshStandardMaterial({ color: 0x1e3a5f, roughness: 0.7, metalness: 0.1 });
        const support = new THREE.MeshStandardMaterial({ color: 0x0f1b33, roughness: 0.9 });

        // Forearm (fixed) resting on a support block
        const forearm = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.5, 3.2, 28), sleeve);
        forearm.rotation.z = Math.PI / 2;
        forearm.position.x = -1.75;
        forearm.castShadow = true;
        scene.add(forearm);
        const block = new THREE.Mesh(new THREE.BoxGeometry(3.0, 0.5, 1.4), support);
        block.position.set(-1.8, -0.78, 0);
        block.receiveShadow = true;
        scene.add(block);

        // Wrist: roll group (about forearm axis) -> flexion group (about z) -> hand
        this.rollGroup = new THREE.Group();
        scene.add(this.rollGroup);
        this.flexGroup = new THREE.Group();
        this.rollGroup.add(this.flexGroup);
        const wrist = new THREE.Mesh(new THREE.SphereGeometry(0.4, 24, 16), skin);
        wrist.scale.set(1, 0.75, 1.05);
        this.flexGroup.add(wrist);

        const palm = new THREE.Mesh(new THREE.BoxGeometry(1.55, 0.42, 1.45), skin);
        palm.position.x = 0.95;
        palm.castShadow = true;
        this.flexGroup.add(palm);

        // Fingers (index -> little finger from the thumb side, -z -> +z)
        this.fingers = [];
        const fingerData = [
            { z: -0.52, lengths: [0.52, 0.34, 0.26] },
            { z: -0.17, lengths: [0.58, 0.38, 0.28] },
            { z: 0.18, lengths: [0.54, 0.36, 0.27] },
            { z: 0.52, lengths: [0.42, 0.28, 0.22] },
        ];
        for (const f of fingerData) {
            const finger = buildFinger(f.lengths, 0.13, skin);
            finger.root.position.set(1.72, 0.0, f.z);
            this.flexGroup.add(finger.root);
            this.fingers.push(finger);
        }
        // Thumb: starts at the palm base on the thumb side (-z), points forward and outwards
        this.thumb = buildFinger([0.5, 0.36, 0.28], 0.15, skin);
        this.thumb.root.position.set(0.45, -0.05, -0.78);
        this.thumb.root.rotation.y = 0.75;
        this.flexGroup.add(this.thumb.root);

        // Sensor board on the back of the hand + its axes
        const board = new THREE.Mesh(new THREE.BoxGeometry(0.62, 0.06, 0.5),
            new THREE.MeshStandardMaterial({ color: 0x1d4ed8, roughness: 0.4, metalness: 0.3 }));
        board.position.set(0.85, 0.25, 0);
        this.flexGroup.add(board);
        this.axes = new THREE.Group();
        this.axes.position.set(0.85, 0.3, 0);
        this.axes.add(new THREE.ArrowHelper(new THREE.Vector3(1, 0, 0), new THREE.Vector3(), 0.9, 0xf87171, 0.18, 0.1));
        this.axes.add(new THREE.ArrowHelper(new THREE.Vector3(0, 0, -1), new THREE.Vector3(), 0.9, 0x34d399, 0.18, 0.1));
        this.axes.add(new THREE.ArrowHelper(new THREE.Vector3(0, 1, 0), new THREE.Vector3(), 0.9, 0x60a5fa, 0.18, 0.1));
        this.axes.visible = showAxes;
        this.flexGroup.add(this.axes);
        this.dirty = true;
    }

    _bindControls() {
        const el = this.renderer.domElement;
        let dragging = false;
        let last = null;
        el.addEventListener("pointerdown", (e) => { dragging = true; last = [e.clientX, e.clientY]; el.setPointerCapture(e.pointerId); });
        el.addEventListener("pointerup", (e) => { dragging = false; el.releasePointerCapture(e.pointerId); });
        el.addEventListener("pointermove", (e) => {
            if (!dragging) { return; }
            const dx = e.clientX - last[0];
            const dy = e.clientY - last[1];
            last = [e.clientX, e.clientY];
            this.cameraState.theta -= dx * 0.008;
            this.cameraState.phi = Math.min(Math.max(this.cameraState.phi - dy * 0.008, 0.2), 1.5);
            this._updateCamera();
        });
        el.addEventListener("wheel", (e) => {
            e.preventDefault();
            this.cameraState.radius = Math.min(Math.max(this.cameraState.radius * (1 + Math.sign(e.deltaY) * 0.08), 3.5), 14);
            this._updateCamera();
        }, { passive: false });
    }

    resetCamera() {
        this.cameraState = { theta: 0.55, phi: 1.1, radius: 6.4 };
        this._updateCamera();
    }

    setAxesVisible(visible) {
        this.axes.visible = visible;
        this.dirty = true;
    }

    _updateCamera() {
        const { theta, phi, radius } = this.cameraState;
        const target = new THREE.Vector3(0.3, 0, 0);
        this.camera.position.set(
            target.x + radius * Math.sin(phi) * Math.sin(theta),
            target.y + radius * Math.cos(phi),
            target.z + radius * Math.sin(phi) * Math.cos(theta),
        );
        this.camera.lookAt(target);
        this.dirty = true;
    }

    _resize() {
        const w = this.container.clientWidth;
        const h = this.container.clientHeight;
        if (w < 2 || h < 2) { return; }
        this.renderer.setSize(w, h, false);
        this.camera.aspect = w / h;
        this.camera.updateProjectionMatrix();
        this.dirty = true;
    }

    /** Set the pose: wrist angle (deg, + flexion), roll (deg), grip (0..100 %). */
    setPose(angleDeg, rollDeg, gripPct) {
        this.target.angle = Math.max(-85, Math.min(85, angleDeg || 0));
        this.target.roll = Math.max(-90, Math.min(90, rollDeg || 0));
        this.target.grip = Math.max(0, Math.min(100, gripPct || 0));
    }

    _frame() {
        if (this.container.offsetParent === null) { return; }      // page hidden: no rendering
        const c = this.current;
        const t = this.target;
        const k = 0.35;    // smoothing between the 25 updates per second
        const moved = Math.abs(t.angle - c.angle) + Math.abs(t.roll - c.roll) + Math.abs(t.grip - c.grip) > 0.01;
        if (!moved && !this.dirty) { return; }
        c.angle += (t.angle - c.angle) * k;
        c.roll += (t.roll - c.roll) * k;
        c.grip += (t.grip - c.grip) * k;

        this.rollGroup.rotation.x = c.roll * DEG;
        this.flexGroup.rotation.z = -c.angle * DEG;
        const g = c.grip / 100;
        for (const finger of this.fingers) {
            finger.joints[0].rotation.z = -g * 80 * DEG;
            finger.joints[1].rotation.z = -g * 95 * DEG;
            finger.joints[2].rotation.z = -g * 60 * DEG;
        }
        this.thumb.joints[0].rotation.z = -g * 25 * DEG;
        this.thumb.joints[1].rotation.z = -g * 40 * DEG;
        this.thumb.joints[2].rotation.z = -g * 35 * DEG;
        this.renderer.render(this.scene, this.camera);
        this.dirty = false;
    }
}
