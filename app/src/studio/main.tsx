import React from 'react';
import ReactDOM from 'react-dom/client';
import { StudioApp } from './App';
import './studio.css';

document.documentElement.classList.add('studio-document');

ReactDOM.createRoot(document.getElementById('studio-root')!).render(
  <React.StrictMode>
    <StudioApp />
  </React.StrictMode>,
);
