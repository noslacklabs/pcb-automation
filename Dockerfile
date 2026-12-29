# KiCad 10, Copper and the CAD kernel at the versions this repository is tested with. ./pcba builds and uses it by itself:
#
#   ./pcba build examples/usb_led/board.py
#
# By hand, with the code that is in the image, on the boards of the current folder:
#
#   docker build -t pcb-automation .
#   docker run --rm -v "$PWD:/work" pcb-automation build boards/my_board/board.py
#
# KiCad publishes its image for x86-64 only; other machines run it in emulation, which is slower.
FROM kicad/kicad:10.0.4-full@sha256:fd4b9a49145872bbb1397d0eee4e10f50e69fbf25b1506d996216d120ff681e1

USER root
COPY --from=ghcr.io/astral-sh/uv:0.11.32@sha256:df4cae8f3a96d175e2e5f992e597550000edbe78fdc2594d5cd8de1a217f504c /uv /usr/local/bin/uv
COPY scripts/setup.py /opt/pcb-automation/scripts/setup.py
COPY requirements /opt/pcb-automation/requirements
# ./pcba runs the image as the user who calls it, who has no account in here: one home folder that everybody may write to
ENV HOME=/home/kicad UV_LINK_MODE=copy
RUN python3 /opt/pcb-automation/scripts/setup.py --venv /opt/pcba-env --no-doctor \
 && rm -rf /home/kicad/.cache \
 && mkdir -p /home/kicad/.config/kicad/10.0 && cp /usr/share/kicad/template/*-lib-table /home/kicad/.config/kicad/10.0/ \
 && printf '#!/bin/sh\nexec /opt/pcba-env/bin/python -m pcb_automation "$@"\n' > /usr/local/bin/pcba && chmod 755 /usr/local/bin/pcba \
 && mkdir -p /work && chmod -R a+rwX /home/kicad /work

# the code comes last: a change of it does not ask for the tools again. ./pcba puts the checkout's own code before it.
COPY . /opt/pcb-automation

# the settings of the machine outside (local.toml) do not hold in here
ENV KICAD_BIN=/usr/bin PCBA_CAD_PYTHON=/opt/pcba-env/bin/python
USER kicad
WORKDIR /work
ENTRYPOINT ["pcba"]
CMD ["doctor"]
