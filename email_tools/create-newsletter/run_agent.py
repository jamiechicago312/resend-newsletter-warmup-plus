#!/usr/bin/env python3
"""
Runs the SDK-based AI agent to create newsletter files.
"""

import argparse
import os
import sys
import signal
from pathlib import Path

try:
    from openhands.sdk import Agent, LLM, LocalConversation, LocalWorkspace, Tool
    from openhands.tools.terminal import TerminalTool
    from openhands.tools.file_editor import FileEditorTool
except ImportError as e:
    print(f"Error: openhands-sdk not installed or missing dependencies: {e}", file=sys.stderr)
    print("Install with: pip install openhands-sdk", file=sys.stderr)
    sys.exit(1)


class TimeoutError(Exception):
    pass


def timeout_handler(signum, frame):
    raise TimeoutError("Agent execution timed out")


def main():
    parser = argparse.ArgumentParser(description='Run AI agent to create newsletter')
    parser.add_argument('--task-file', required=True, help='Path to task description file')
    parser.add_argument('--newsletter-date', required=True, help='Newsletter date (YYYYMMDD)')
    parser.add_argument('--issue-number', required=True, help='GitHub issue number')
    args = parser.parse_args()
    
    # Read task from file
    task_file = Path(args.task_file)
    if not task_file.exists():
        print(f"Error: Task file not found: {args.task_file}", file=sys.stderr)
        sys.exit(1)
    
    task = task_file.read_text()
    
    # Get required environment variables
    llm_api_key = os.environ.get('LLM_API_KEY')
    github_token = os.environ.get('GITHUB_TOKEN')
    
    if not llm_api_key:
        print("Error: LLM_API_KEY environment variable not set", file=sys.stderr)
        sys.exit(1)
    
    # Configure LLM
    llm = LLM(
        model=os.environ.get("LLM_MODEL", "openhands/gpt-5.4"),
        api_key=llm_api_key,
        base_url=os.environ.get("LLM_BASE_URL"),
    )
    
    # Configure agent with necessary tools for file operations
    # Note: Browser tool removed as it causes the agent to hang
    agent = Agent(
        llm=llm,
        tools=[
            Tool(name=TerminalTool.name),  # For running bash commands
            Tool(name=FileEditorTool.name),  # For creating and editing newsletter files
        ]
    )
    
    # Set up workspace (current directory)
    workspace = LocalWorkspace(working_dir=Path.cwd())
    
    # Create conversation with strict iteration limit to prevent getting stuck
    conversation = LocalConversation(
        agent=agent,
        workspace=workspace,
        secrets={'GITHUB_TOKEN': github_token} if github_token else None,
        max_iteration_per_run=50,  # Strict limit to prevent hanging
    )
    
    # Run the agent
    print(f"Starting AI agent to create newsletter for {args.newsletter_date}...")
    try:
        # Send the task to the agent
        conversation.send_message(task)
        
        # Run the agent processing loop with timeout
        # Set timeout to 4 minutes (240 seconds) to ensure we exit before GitHub Actions timeout
        print("Agent is working... (this may take a few minutes, max 4 minutes)")
        signal.signal(signal.SIGALRM, timeout_handler)
        signal.alarm(240)  # 4 minute timeout
        
        try:
            conversation.run()
            signal.alarm(0)  # Cancel the alarm if run() completes
            print("Agent execution completed normally")
        except TimeoutError:
            signal.alarm(0)  # Cancel the alarm
            print("Agent execution reached timeout - checking if files were created...")
        
        print("Verifying newsletter files...")
        
        # Verify that the expected files were created
        newsletter_dir = Path(f"email_tools/templates/{args.newsletter_date}-newsletter")
        expected_files = [
            newsletter_dir / "subject.jinja2",
            newsletter_dir / "body.jinja2",
            newsletter_dir / "draft.md"
        ]
        
        missing_files = [f for f in expected_files if not f.exists()]
        
        if missing_files:
            print(f"❌ Newsletter creation incomplete. Missing files:", file=sys.stderr)
            for f in missing_files:
                print(f"  - {f}", file=sys.stderr)
            print(f"\nExpected directory: {newsletter_dir}", file=sys.stderr)
            if newsletter_dir.exists():
                print(f"Directory exists but files are missing. Contents:", file=sys.stderr)
                for item in newsletter_dir.iterdir():
                    print(f"  - {item.name}", file=sys.stderr)
            else:
                print(f"Directory does not exist.", file=sys.stderr)
            sys.exit(1)
        
        print(f"✅ Newsletter files created successfully for {args.newsletter_date}")
        print(f"Created files:")
        for f in expected_files:
            print(f"  - {f}")
        sys.exit(0)
    except Exception as e:
        print(f"❌ Failed to create newsletter: {e}", file=sys.stderr)
        sys.exit(1)
    finally:
        conversation.close()


if __name__ == '__main__':
    main()
