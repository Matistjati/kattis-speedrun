FROM golang:1.26.4-alpine
# Go compiles its standard library on first use; do that once, here.
ENV GOCACHE=/gocache GOTELEMETRY=off GOTOOLCHAIN=local GOFLAGS=-buildvcs=false
RUN go build std && chmod -R a+rX /gocache
