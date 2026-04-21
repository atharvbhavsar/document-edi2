import { useEffect, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { motion } from 'framer-motion';

export default function LoginCallback() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const [error, setError] = useState(null);
  const [processing, setProcessing] = useState(true);

  useEffect(() => {
    const handleCallback = async () => {
      const code = searchParams.get('code');
      const state = searchParams.get('state');
      const errorParam = searchParams.get('error');
      const provider = searchParams.get('provider');

      if (errorParam) {
        setError(`Authentication failed: ${errorParam}`);
        setTimeout(() => navigate('/login'), 3000);
        return;
      }

      if (!code || !state) {
        setError('Missing authentication parameters');
        setTimeout(() => navigate('/login'), 3000);
        return;
      }

      // Verify state to prevent CSRF
      const savedState = sessionStorage.getItem('oauth_state');
      const savedVerifier = sessionStorage.getItem('oauth_code_verifier');
      const savedProvider = sessionStorage.getItem('oauth_provider');

      if (state !== savedState) {
        setError('State mismatch - possible CSRF attack');
        sessionStorage.clear();
        setTimeout(() => navigate('/login'), 3000);
        return;
      }

      try {
        const INSFORGE_API_URL = import.meta.env.VITE_INSFORGE_API_URL || 'https://api.insforge.dev';

        // Exchange code for token
        const callbackUrl = `${window.location.origin}/login/callback`;

        const tokenResponse = await fetch(`${INSFORGE_API_URL}/api/auth/oauth/${provider || 'google'}/callback`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
          },
          body: JSON.stringify({
            code,
            code_verifier: savedVerifier,
            redirect_uri: callbackUrl
          })
        });

        if (!tokenResponse.ok) {
          throw new Error('Token exchange failed');
        }

        const data = await tokenResponse.json();

        // Store tokens and user data
        localStorage.setItem('auth_token', data.access_token);
        if (data.refresh_token) {
          localStorage.setItem('refresh_token', data.refresh_token);
        }
        localStorage.setItem('user', JSON.stringify(data.user));

        // Clear OAuth session data
        sessionStorage.removeItem('oauth_state');
        sessionStorage.removeItem('oauth_code_verifier');
        sessionStorage.removeItem('oauth_provider');

        // Redirect to app
        navigate('/app');
      } catch (err) {
        console.error('OAuth callback error:', err);
        setError('Authentication failed. Please try again.');
        setTimeout(() => navigate('/login'), 3000);
      }
    };

    handleCallback();
  }, [searchParams, navigate]);

  return (
    <div className="login-page">
      <div className="login-bg">
        <div className="grid-pattern" />
        <div className="gradient-orb gradient-orb--1" />
        <div className="gradient-orb gradient-orb--2" />
      </div>

      <motion.div
        className="login-container"
        initial={{ opacity: 0, y: 30 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.6 }}
      >
        <div className="login-card" style={{ textAlign: 'center' }}>
          {error ? (
            <>
              <div style={{ fontSize: '64px', marginBottom: '24px' }}>❌</div>
              <h2 style={{ marginBottom: '16px', color: '#ef4444' }}>Authentication Failed</h2>
              <p style={{ color: '#94a3b8' }}>{error}</p>
              <p style={{ marginTop: '24px', color: '#64748b', fontSize: '14px' }}>Redirecting to login...</p>
            </>
          ) : (
            <>
              <motion.div
                animate={{ rotate: 360 }}
                transition={{ duration: 1, repeat: Infinity, ease: 'linear' }}
                style={{ fontSize: '64px', marginBottom: '24px' }}
              >
                ⚡
              </motion.div>
              <h2 style={{ marginBottom: '16px' }}>Authenticating...</h2>
              <p style={{ color: '#94a3b8' }}>Please wait while we complete the sign-in process.</p>
            </>
          )}
        </div>
      </motion.div>
    </div>
  );
}