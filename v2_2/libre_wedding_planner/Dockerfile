# Apply the Hong Kong presentation to the same upstream application used by the task.
FROM osworld-web-local/libre-wedding-planner-frontend:dev
USER root
COPY localize.cjs settings.css /tmp/wedding-ui/
RUN node /tmp/wedding-ui/localize.cjs
COPY healthz /app/public/_osworld/healthz
USER nextjs
HEALTHCHECK --interval=15s --timeout=5s CMD ["node","-e","fetch('http://127.0.0.1:3000/_osworld/healthz',{redirect:'error'}).then(async r=>process.exit(r.ok && (await r.json()).status==='ok'?0:1)).catch(()=>process.exit(1))"]
