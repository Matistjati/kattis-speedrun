FROM mcr.microsoft.com/dotnet/sdk:10.0-alpine
ENV DOTNET_CLI_TELEMETRY_OPTOUT=1 DOTNET_NOLOGO=1 DOTNET_SKIP_FIRST_TIME_EXPERIENCE=1 DOTNET_CLI_HOME=/tmp
COPY kattis.csproj /project/
RUN cd /project && dotnet restore && chmod -R a+rX /project
