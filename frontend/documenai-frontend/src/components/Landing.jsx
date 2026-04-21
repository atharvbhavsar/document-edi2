import { useState, useEffect, useRef } from 'react';
import './Landing.css';

const features = [
  {
    icon: '🧠',
    title: 'RAG Technology',
    description: 'Combines retrieval and generation for accurate, context-aware answers from your documents.'
  },
  {
    icon: '📄',
    title: 'Multi-Format Support',
    description: 'Upload PDFs, images, markdown, and text files. Our OCR handles scanned documents too.'
  },
  {
    icon: '🔗',
    title: 'Advanced Chunking',
    description: 'Intelligent document splitting with parent-child relationships for better context.'
  },
  {
    icon: '🔍',
    title: 'Hybrid Search',
    description: 'Combines semantic and keyword search for comprehensive document understanding.'
  },
  {
    icon: '🎙️',
    title: 'Voice Interaction',
    description: 'Speak to your documents in multiple languages with real-time transcription.'
  },
  {
    icon: '⚡',
    title: 'Lightning Fast',
    description: 'Optimized retrieval pipeline delivers answers in seconds, not minutes.'
  }
];

const steps = [
  {
    number: '01',
    title: 'Upload Documents',
    description: 'Drag and drop your PDFs, images, or text files. Our system processes them instantly.',
    icon: '📤'
  },
  {
    number: '02',
    title: 'AI Indexes Content',
    description: 'Advanced NLP breaks down your documents into smart chunks with semantic understanding.',
    icon: '⚙️'
  },
  {
    number: '03',
    title: 'Ask Questions',
    description: 'Query your documents in natural language. Get cited answers from the source material.',
    icon: '💬'
  },
  {
    number: '04',
    title: 'Get Insights',
    description: 'Receive accurate, context-aware responses powered by state-of-the-art LLMs.',
    icon: '🎯'
  }
];

const stats = [
  { value: '99.2%', label: 'Accuracy Rate' },
  { value: '50K+', label: 'Documents Processed' },
  { value: '3.2s', label: 'Avg Response Time' },
  { value: '10M+', label: 'Tokens Indexed' }
];

function FloatingParticle({ delay, x, y, size }) {
  return (
    <div
      className="particle"
      style={{
        left: `${x}%`,
        top: `${y}%`,
        width: size,
        height: size,
        animationDelay: `${delay}s`
      }}
    />
  );
}

function AnimatedCounter({ end, duration = 2000 }) {
  const [count, setCount] = useState(0);
  const [started, setStarted] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting && !started) {
          setStarted(true);
        }
      },
      { threshold: 0.5 }
    );

    if (ref.current) {
      observer.observe(ref.current);
    }

    return () => observer.disconnect();
  }, [started]);

  useEffect(() => {
    if (!started) return;

    const numericValue = parseFloat(end.replace(/[^0-9.]/g, ''));
    const suffix = end.replace(/[0-9.]/g, '');
    const steps = 60;
    const increment = numericValue / steps;
    let current = 0;

    const timer = setInterval(() => {
      current += increment;
      if (current >= numericValue) {
        setCount(numericValue);
        clearInterval(timer);
      } else {
        setCount(current);
      }
    }, duration / steps);

    return () => clearInterval(timer);
  }, [started, end, duration]);

  const suffix = end.replace(/[0-9.]/g, '');
  const displayValue = typeof end === 'string' && end.includes('+')
    ? Math.floor(count).toLocaleString() + suffix
    : count.toFixed(end.includes('.') ? 1 : 0) + suffix;

  return <span ref={ref}>{displayValue}</span>;
}

function FeatureCard({ feature, index }) {
  const [visible, setVisible] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) {
          setTimeout(() => setVisible(true), index * 100);
        }
      },
      { threshold: 0.2 }
    );

    if (ref.current) observer.observe(ref.current);
    return () => observer.disconnect();
  }, [index]);

  return (
    <div
      ref={ref}
      className={`feature-card ${visible ? 'feature-card--visible' : ''}`}
      style={{ transitionDelay: `${index * 100}ms` }}
    >
      <div className="feature-icon">{feature.icon}</div>
      <h3 className="feature-title">{feature.title}</h3>
      <p className="feature-description">{feature.description}</p>
      <div className="feature-glow" />
    </div>
  );
}

function StepCard({ step, index }) {
  const [visible, setVisible] = useState(false);
  const ref = useRef(null);

  useEffect(() => {
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) setVisible(true);
      },
      { threshold: 0.3 }
    );

    if (ref.current) observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      className={`step-card ${visible ? 'step-card--visible' : ''}`}
      style={{ transitionDelay: `${index * 150}ms` }}
    >
      <div className="step-number">{step.number}</div>
      <div className="step-icon">{step.icon}</div>
      <h3 className="step-title">{step.title}</h3>
      <p className="step-description">{step.description}</p>
      {index < steps.length - 1 && <div className="step-connector" />}
    </div>
  );
}

export default function Landing() {
  const [heroLoaded, setHeroLoaded] = useState(false);
  const [mousePosition, setMousePosition] = useState({ x: 0, y: 0 });

  useEffect(() => {
    setTimeout(() => setHeroLoaded(true), 100);
  }, []);

  useEffect(() => {
    const handleMouseMove = (e) => {
      const x = (e.clientX / window.innerWidth - 0.5) * 20;
      const y = (e.clientY / window.innerHeight - 0.5) * 20;
      setMousePosition({ x, y });
    };

    window.addEventListener('mousemove', handleMouseMove);
    return () => window.removeEventListener('mousemove', handleMouseMove);
  }, []);

  const handleGetStarted = () => {
    window.location.href = '/app';
  };

  return (
    <div className="landing">
      {/* Navigation */}
      <nav className="navbar">
        <div className="navbar-brand">
          <span className="brand-icon">⚡</span>
          <span className="brand-text">DocuMentor AI</span>
        </div>
        <div className="navbar-links">
          <a href="#features" className="nav-link">Features</a>
          <a href="#how-it-works" className="nav-link">How It Works</a>
          <a href="#pricing" className="nav-link">Pricing</a>
        </div>
        <div className="navbar-actions">
          <button className="btn btn--ghost" onClick={() => window.location.href = '/login'}>
            Login
          </button>
          <button className="btn btn--primary" onClick={handleGetStarted}>
            Get Started
          </button>
        </div>
      </nav>

      {/* Hero Section */}
      <section className="hero">
        <div className="hero-bg">
          <div className="grid-pattern" />
          <div className="gradient-orb gradient-orb--1"
               style={{ transform: `translate(${mousePosition.x * 0.5}px, ${mousePosition.y * 0.5}px)` }} />
          <div className="gradient-orb gradient-orb--2"
               style={{ transform: `translate(${-mousePosition.x * 0.3}px, ${-mousePosition.y * 0.3}px)` }} />
          {[...Array(20)].map((_, i) => (
            <FloatingParticle
              key={i}
              delay={i * 0.5}
              x={Math.random() * 100}
              y={Math.random() * 100}
              size={Math.random() * 4 + 2}
            />
          ))}
        </div>

        <div className="hero-content" style={{
          transform: `translate(${mousePosition.x * 0.1}px, ${mousePosition.y * 0.1}px)`
        }}>
          <div className={`hero-badge ${heroLoaded ? 'hero-badge--visible' : ''}`}>
            <span className="badge-pulse" />
            Now with Voice AI Integration
          </div>

          <h1 className={`hero-title ${heroLoaded ? 'hero-title--visible' : ''}`}>
            <span className="title-line">Transform Your</span>
            <span className="title-line title-accent">Documents Into</span>
            <span className="title-line">Intelligence</span>
          </h1>

          <p className={`hero-subtitle ${heroLoaded ? 'hero-subtitle--visible' : ''}`}>
            Upload any document and ask questions in natural language.
            Powered by RAG, OCR, and advanced NLP for precise, cited answers.
          </p>

          <div className={`hero-actions ${heroLoaded ? 'hero-actions--visible' : ''}`}>
            <button className="btn btn--primary btn--large" onClick={handleGetStarted}>
              <span>Start Free Trial</span>
              <span className="btn-icon">→</span>
            </button>
            <button className="btn btn--outline btn--large">
              <span>Watch Demo</span>
              <span className="btn-icon">▶</span>
            </button>
          </div>

          <div className={`hero-trust ${heroLoaded ? 'hero-trust--visible' : ''}`}>
            <span className="trust-text">Trusted by researchers at</span>
            <div className="trust-logos">
              <span className="trust-logo">🏛️ Academic</span>
              <span className="trust-logo">⚖️ Legal</span>
              <span className="trust-logo">💼 Corporate</span>
            </div>
          </div>
        </div>

        <div className="hero-visual">
          <div className={`floating-card floating-card--1 ${heroLoaded ? 'floating-card--visible' : ''}`}>
            <div className="card-icon">📄</div>
            <div className="card-content">
              <span className="card-title">Research Paper.pdf</span>
              <span className="card-status">✓ Indexed</span>
            </div>
          </div>
          <div className={`floating-card floating-card--2 ${heroLoaded ? 'floating-card--visible' : ''}`}>
            <div className="card-icon">💬</div>
            <div className="card-content">
              <span className="card-title">Query processed</span>
              <span className="card-status">0.8s response</span>
            </div>
          </div>
          <div className={`floating-card floating-card--3 ${heroLoaded ? 'floating-card--visible' : ''}`}>
            <div className="card-icon">🎯</div>
            <div className="card-content">
              <span className="card-title">98.5% accuracy</span>
              <span className="card-status">Confidence score</span>
            </div>
          </div>
        </div>

        <div className="scroll-indicator">
          <div className="scroll-arrow">↓</div>
          <span>Scroll to explore</span>
        </div>
      </section>

      {/* Stats Section */}
      <section className="stats-section">
        <div className="stats-grid">
          {stats.map((stat, i) => (
            <div key={i} className="stat-item">
              <div className="stat-value">
                <AnimatedCounter end={stat.value} />
              </div>
              <div className="stat-label">{stat.label}</div>
            </div>
          ))}
        </div>
      </section>

      {/* Features Section */}
      <section id="features" className="features-section">
        <div className="section-header">
          <span className="section-tag">Features</span>
          <h2 className="section-title">Everything You Need to <span className="text-accent">Master Your Documents</span></h2>
          <p className="section-subtitle">
            From ingestion to insight, DocuMentor AI handles the entire document intelligence pipeline.
          </p>
        </div>

        <div className="features-grid">
          {features.map((feature, index) => (
            <FeatureCard key={index} feature={feature} index={index} />
          ))}
        </div>
      </section>

      {/* How It Works Section */}
      <section id="how-it-works" className="steps-section">
        <div className="section-header">
          <span className="section-tag">How It Works</span>
          <h2 className="section-title">From Upload to <span className="text-accent">Insights</span> in Minutes</h2>
          <p className="section-subtitle">
            Four simple steps to unlock the knowledge hidden in your documents.
          </p>
        </div>

        <div className="steps-grid">
          {steps.map((step, index) => (
            <StepCard key={index} step={step} index={index} />
          ))}
        </div>
      </section>

      {/* CTA Section */}
      <section className="cta-section">
        <div className="cta-glow" />
        <div className="cta-content">
          <h2 className="cta-title">Ready to Transform Your Documents?</h2>
          <p className="cta-subtitle">
            Join thousands of researchers, lawyers, and professionals who trust DocuMentor AI.
          </p>
          <div className="cta-actions">
            <button className="btn btn--white btn--large" onClick={handleGetStarted}>
              <span>Start Free Trial</span>
              <span className="btn-icon">→</span>
            </button>
            <button className="btn btn--outline-white btn--large">
              <span>Schedule Demo</span>
            </button>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="footer">
        <div className="footer-content">
          <div className="footer-brand">
            <span className="brand-icon">⚡</span>
            <span className="brand-text">DocuMentor AI</span>
            <p className="footer-tagline">Powering document intelligence for everyone.</p>
          </div>
          <div className="footer-links">
            <div className="footer-column">
              <h4>Product</h4>
              <a href="#features">Features</a>
              <a href="#pricing">Pricing</a>
              <a href="#">API</a>
            </div>
            <div className="footer-column">
              <h4>Company</h4>
              <a href="#">About</a>
              <a href="#">Blog</a>
              <a href="#">Careers</a>
            </div>
            <div className="footer-column">
              <h4>Legal</h4>
              <a href="#">Privacy</a>
              <a href="#">Terms</a>
              <a href="#">Security</a>
            </div>
          </div>
        </div>
        <div className="footer-bottom">
          <span>© 2024 DocuMentor AI. All rights reserved.</span>
        </div>
      </footer>
    </div>
  );
}