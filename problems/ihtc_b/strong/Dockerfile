FROM node:20-bookworm AS builder
WORKDIR /build
COPY sdu/ /build/sdu/
COPY lajci/ /build/lajci/
COPY sdu-single-core.patch /build/sdu-single-core.patch
RUN cd /build/sdu && git apply /build/sdu-single-core.patch && make -j3
RUN g++ -O3 -std=c++20 -pthread -I/build/lajci/workspace_template/include /build/lajci/main.cpp -o /build/lajci/lajci

FROM builder AS candidate
COPY candidate/ /build/candidate/
ARG CANDIDATE=0
RUN mkdir /build/candidate-bin && if [ "$CANDIDATE" = 1 ]; then g++ -O3 -std=c++20 -pthread -I/build/lajci/workspace_template/include /build/candidate/search.cpp -o /build/candidate-bin/strong; fi

FROM discovery-ihtc:local
COPY --from=builder /build/sdu/build/main /usr/local/bin/sdu
COPY --from=builder /build/lajci/lajci /usr/local/bin/lajci
COPY --from=candidate /build/candidate-bin/ /usr/local/bin/
COPY --from=builder /build/sdu/LICENSE /usr/local/share/licenses/ihtc-strong/sdu/LICENSE
COPY --from=builder /build/sdu/CITATION.cff /usr/local/share/licenses/ihtc-strong/sdu/CITATION.cff
COPY --from=builder /build/lajci/LICENSE /usr/local/share/licenses/ihtc-strong/lajci/LICENSE
COPY --from=builder /build/lajci/README.md /usr/local/share/licenses/ihtc-strong/lajci/README.md
COPY --from=builder /build/lajci/JSON-LICENSE /usr/local/share/licenses/ihtc-strong/JSON-LICENSE
USER 65532:65532
