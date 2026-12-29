package recorder

import (
	"compress/gzip"
	"context"
	"database/sql"
	"database/sql/driver"
	"encoding/csv"
	"errors"
	"fmt"
	"io"
	"os"
	"path/filepath"
	"testing"
)

var errMemoryLimit = errors.New("memory limit exceeded")

// pagedDatabase holds a number of rows, and fails on the page that starts at failAt. If failAt is negative, it never
// fails.
type pagedDatabase struct {
	rows   int
	failAt int
}

func (d pagedDatabase) Connect(context.Context) (driver.Conn, error) { return pagedConn{d}, nil }
func (d pagedDatabase) Driver() driver.Driver                        { return nil }

type pagedConn struct{ database pagedDatabase }

func (pagedConn) Prepare(string) (driver.Stmt, error) { return nil, errors.New("not supported") }
func (pagedConn) Begin() (driver.Tx, error)           { return nil, errors.New("not supported") }
func (pagedConn) Close() error                        { return nil }

func (c pagedConn) QueryContext(_ context.Context, query string, _ []driver.NamedValue) (driver.Rows, error) {
	var limit, offset int
	if _, err := fmt.Sscanf(query, "SELECT id FROM spans LIMIT %d OFFSET %d", &limit, &offset); err != nil {
		return nil, fmt.Errorf("unexpected query %q: %w", query, err)
	}
	if offset == c.database.failAt {
		return nil, errMemoryLimit
	}
	return &page{next: offset, end: min(offset+limit, c.database.rows)}, nil
}

type page struct{ next, end int }

func (*page) Columns() []string { return []string{"id"} }
func (*page) Close() error      { return nil }

func (p *page) Next(dest []driver.Value) error {
	if p.next >= p.end {
		return io.EOF
	}
	dest[0] = int64(p.next)
	p.next++
	return nil
}

func TestExportQuery(t *testing.T) {
	const query = "SELECT id FROM spans"

	t.Run("every page ends up in the file", func(t *testing.T) {
		rows := 2*batchSize + 5
		dir := t.TempDir()
		db := sql.OpenDB(pagedDatabase{rows: rows, failAt: -1})
		defer db.Close()

		if err := exportQuery(context.Background(), db, dir, "spans", query); err != nil {
			t.Fatalf("exportQuery: %v", err)
		}
		if got := countRows(t, filepath.Join(dir, "spans.tsv.gz")); got != rows {
			t.Errorf("got %d rows, want %d", got, rows)
		}
		assertFiles(t, dir, "spans.tsv.gz")
	})

	t.Run("a failed page leaves no file behind", func(t *testing.T) {
		dir := t.TempDir()
		db := sql.OpenDB(pagedDatabase{rows: 3 * batchSize, failAt: 2 * batchSize})
		defer db.Close()

		if err := exportQuery(context.Background(), db, dir, "spans", query); !errors.Is(err, errMemoryLimit) {
			t.Fatalf("got error %v, want %v", err, errMemoryLimit)
		}
		assertFiles(t, dir)
	})

	t.Run("a table without rows gets no file", func(t *testing.T) {
		dir := t.TempDir()
		db := sql.OpenDB(pagedDatabase{rows: 0, failAt: -1})
		defer db.Close()

		if err := exportQuery(context.Background(), db, dir, "spans", query); err != nil {
			t.Fatalf("exportQuery: %v", err)
		}
		assertFiles(t, dir)
	})
}

func countRows(t *testing.T, path string) int {
	t.Helper()
	file, err := os.Open(path)
	if err != nil {
		t.Fatalf("open: %v", err)
	}
	defer file.Close()
	unzipped, err := gzip.NewReader(file)
	if err != nil {
		t.Fatalf("gzip: %v", err)
	}
	reader := csv.NewReader(unzipped)
	reader.Comma = '\t'
	records, err := reader.ReadAll()
	if err != nil {
		t.Fatalf("read: %v", err)
	}
	return len(records) - 1 // without the header
}

func assertFiles(t *testing.T, dir string, want ...string) {
	t.Helper()
	entries, err := os.ReadDir(dir)
	if err != nil {
		t.Fatalf("read %s: %v", dir, err)
	}
	var got []string
	for _, entry := range entries {
		got = append(got, entry.Name())
	}
	if fmt.Sprint(got) != fmt.Sprint(want) {
		t.Errorf("got files %v, want %v", got, want)
	}
}
