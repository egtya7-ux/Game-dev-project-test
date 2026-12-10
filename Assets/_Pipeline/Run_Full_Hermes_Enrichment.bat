@echo off
title Hermes 3-Worker Swarm - Full Library Enrichment
python "G:\Games-dev\Assets\_Pipeline\worker_hermes_swarm.py" --batch-size 15 --max-batches 999 --workers 3
python "G:\Games-dev\Assets\_Pipeline\layer3_build_studio_gallery.py"
echo DONE!
pause >nul
