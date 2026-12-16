/**
 * Premium Particle Background System
 * Configurable via Admin Panel (API: /admin/api/particles)
 */
class ParticleSystem {
    constructor(canvasId) {
        this.canvas = document.getElementById(canvasId);
        if (!this.canvas) return;
        this.ctx = this.canvas.getContext('2d');
        this.particles = [];
        this.mouse = { x: null, y: null, radius: 120 };
        this.config = {
            enabled: true,
            falling_enabled: true,
            connecting_lines: true,
            mouse_interaction: true,
            particle_color: '#63b3ed',
            particle_color2: '#805ad5',
            line_color: '#3182ce',
            speed: 1.0,
            density: 60,
            size_min: 1.0,
            size_max: 3.5,
            opacity: 0.6,
            direction: 'down'
        };
        this.running = false;
        this.resize();
        window.addEventListener('resize', () => this.resize());
        window.addEventListener('mousemove', (e) => {
            this.mouse.x = e.clientX;
            this.mouse.y = e.clientY;
        });
        window.addEventListener('mouseout', () => {
            this.mouse.x = null;
            this.mouse.y = null;
        });
        this.loadConfig();
    }

    async loadConfig() {
        try {
            const res = await fetch('/admin/api/particles');
            if (res.ok) {
                this.config = await res.json();
            }
        } catch (e) {}
        if (this.config.enabled) {
            this.init();
            this.start();
        }
    }

    resize() {
        this.canvas.width = window.innerWidth;
        this.canvas.height = window.innerHeight;
    }

    init() {
        this.particles = [];
        const count = this.config.density || 60;
        for (let i = 0; i < count; i++) {
            this.particles.push(this.createParticle());
        }
    }

    createParticle() {
        const size = this.config.size_min + Math.random() * (this.config.size_max - this.config.size_min);
        const colors = [this.config.particle_color, this.config.particle_color2];
        let vy = (Math.random() * 0.5 + 0.2) * this.config.speed;
        if (this.config.direction === 'up') vy = -vy;
        else if (this.config.direction === 'random') vy = (Math.random() - 0.5) * this.config.speed;
        
        return {
            x: Math.random() * this.canvas.width,
            y: Math.random() * this.canvas.height,
            size: size,
            vx: (Math.random() - 0.5) * 0.3 * this.config.speed,
            vy: this.config.falling_enabled ? vy : (Math.random() - 0.5) * 0.3 * this.config.speed,
            color: colors[Math.floor(Math.random() * colors.length)],
            opacity: this.config.opacity * (0.5 + Math.random() * 0.5)
        };
    }

    draw() {
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
        
        for (let i = 0; i < this.particles.length; i++) {
            const p = this.particles[i];
            
            // Mouse interaction
            if (this.config.mouse_interaction && this.mouse.x !== null) {
                const dx = this.mouse.x - p.x;
                const dy = this.mouse.y - p.y;
                const dist = Math.sqrt(dx * dx + dy * dy);
                if (dist < this.mouse.radius) {
                    const force = (this.mouse.radius - dist) / this.mouse.radius;
                    p.x -= dx * force * 0.03;
                    p.y -= dy * force * 0.03;
                }
            }
            
            // Move
            p.x += p.vx;
            p.y += p.vy;
            
            // Wrap
            if (p.y > this.canvas.height + 10) p.y = -10;
            if (p.y < -10) p.y = this.canvas.height + 10;
            if (p.x > this.canvas.width + 10) p.x = -10;
            if (p.x < -10) p.x = this.canvas.width + 10;
            
            // Draw particle
            this.ctx.beginPath();
            this.ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
            this.ctx.fillStyle = p.color;
            this.ctx.globalAlpha = p.opacity;
            this.ctx.fill();
            this.ctx.globalAlpha = 1;
            
            // Connecting lines
            if (this.config.connecting_lines) {
                for (let j = i + 1; j < this.particles.length; j++) {
                    const p2 = this.particles[j];
                    const dx = p.x - p2.x;
                    const dy = p.y - p2.y;
                    const dist = Math.sqrt(dx * dx + dy * dy);
                    if (dist < 120) {
                        this.ctx.beginPath();
                        this.ctx.strokeStyle = this.config.line_color;
                        this.ctx.globalAlpha = (1 - dist / 120) * this.config.opacity * 0.5;
                        this.ctx.lineWidth = 0.5;
                        this.ctx.moveTo(p.x, p.y);
                        this.ctx.lineTo(p2.x, p2.y);
                        this.ctx.stroke();
                        this.ctx.globalAlpha = 1;
                    }
                }
            }
        }
    }

    animate() {
        if (!this.running) return;
        this.draw();
        requestAnimationFrame(() => this.animate());
    }

    start() {
        if (this.running) return;
        this.running = true;
        this.animate();
    }

    stop() {
        this.running = false;
        this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    }
}

if(document.getElementById('particle-canvas'))window.particleSystem=new ParticleSystem('particle-canvas');
