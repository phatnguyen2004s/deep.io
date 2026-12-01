#!/bin/zsh
cd /Users/macintosh/iDo/deep.io
for cfg in ${CFGS:-off plan}; do
  for c in alpha beta; do
    out=data/bench/thinkCalc/$cfg/$c
    mkdir -p $out
    if [ $cfg = off ]; then flag=--no-think; else flag=--think; fi
    echo "== $cfg $c $(date +%T)"
    DEEPIO_STORE=$c uv run deepio bench qa --questions data/bench/thinkCalc/${c}Questions.json --out $out $flag > $out/log.txt 2>&1
    grep -E "^[aq][0-9]+ " $out/log.txt
  done
done
echo "== xong $(date +%T)"
