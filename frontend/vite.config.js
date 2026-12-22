import react from "@vitejs/plugin-react";
export default { plugins: [react()], server: { proxy: { "/api": { target: "http://127.0.0.1:8000", ws: true } } } };
