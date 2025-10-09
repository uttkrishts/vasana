# Health Summary System - React Frontend

Modern React frontend built with TypeScript, Vite, TailwindCSS, and Lucide icons.

## Features

- ✨ Modern, beautiful UI with TailwindCSS
- 🎯 TypeScript for type safety
- 🚀 Fast development with Vite
- 📱 Fully responsive design
- 🎨 Clean component architecture
- 🔍 Real-time ticket validation
- 💬 Interactive chat interface
- 📋 Copy and download summaries

## Prerequisites

- Node.js 18+ and npm
- Backend server running on port 8000

## Quick Start

```bash
# Install dependencies
npm install

# Start development server
npm run dev

# Build for production
npm run build

# Preview production build
npm run preview
```

## Development

The app will run on `http://localhost:3000` and proxy API requests to `http://localhost:8000`.

### Project Structure

```
src/
├── api/              # API client
├── components/       # React components
│   ├── ui/          # Reusable UI components
│   ├── TicketInput.tsx
│   ├── SummaryDisplay.tsx
│   └── ChatInterface.tsx
├── App.tsx          # Main app component
├── main.tsx         # Entry point
└── index.css        # Global styles
```

### API Integration

The frontend connects to the backend API at `/api/v1`:

- `GET /api/v1/tickets/{id}/validate` - Validate ticket
- `POST /api/v1/summary/generate` - Generate summary
- `POST /api/v1/chat` - Chat with summary

### Customization

**Colors**: Edit `tailwind.config.js` and `src/index.css`

**Components**: Modify files in `src/components/`

**API endpoint**: Change `API_BASE` in `src/api/client.ts`

## Building for Production

```bash
# Build
npm run build

# Output in dist/ folder
```

The built files can be served by the FastAPI backend or any static file server.

## Tech Stack

- **React 18** - UI framework
- **TypeScript** - Type safety
- **Vite** - Build tool
- **TailwindCSS** - Styling
- **Lucide React** - Icons
- **Class Variance Authority** - Component variants

## Browser Support

- Chrome/Edge (latest)
- Firefox (latest)
- Safari (latest)
