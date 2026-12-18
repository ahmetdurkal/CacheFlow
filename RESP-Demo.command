#!/bin/sh
cd "$(dirname "$0")" || exit 1
python3 examples/resp_wire.py
printf 'Kapatmak için Enter tuşuna bas. '
read -r cevap
