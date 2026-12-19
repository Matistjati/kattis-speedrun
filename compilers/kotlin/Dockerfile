FROM eclipse-temurin:25-jdk
ADD https://github.com/JetBrains/kotlin/releases/download/v2.4.0/kotlin-compiler-2.4.0.zip /opt/kotlin.zip
RUN cd /opt && jar xf kotlin.zip && rm kotlin.zip && chmod -R a+rX kotlinc && chmod a+x kotlinc/bin/*
ENV PATH=/opt/kotlinc/bin:$PATH
