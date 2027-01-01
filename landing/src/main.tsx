import React from 'react';
import ReactDOM from 'react-dom/client';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import App from './App';
import Pricing from './pages/Pricing';
import Support from './pages/Support';
import Downloads from './pages/Downloads';
import Projects from './pages/Projects';
import { DocPage, privacyDoc, termsDoc } from './pages/Documents';
import './styles.css';
import './mobile.css';

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<App />} />
        <Route path="/pricing" element={<Pricing />} />
        <Route path="/support" element={<Support />} />
        <Route path="/downloads" element={<Downloads />} />
        <Route path="/projects" element={<Projects />} />
        <Route path="/privacy" element={<DocPage doc={privacyDoc} />} />
        <Route path="/terms" element={<DocPage doc={termsDoc} />} />
      </Routes>
    </BrowserRouter>
  </React.StrictMode>,
);
